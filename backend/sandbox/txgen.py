"""Synthetic banking transaction generator and verification runner."""

from __future__ import annotations

import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from backend.sandbox.ledger import Ledger
from backend.sandbox.signing import (
    canonicalize_payload,
    ensure_signing_keys,
    sign,
    verify,
)
from backend.schemas import HandshakeResult, TxResult

BANKING_CHANNELS = ("ch_03", "ch_04", "ch_05", "ch_06", "ch_07", "ch_10")


def generate_transactions(
    count: int = 200,
    tamper_rate: float = 0.05,
    seed: int = 42,
    key_path: Optional[Path | str] = None,
    channel_ids: tuple[str, ...] = BANKING_CHANNELS,
) -> list[dict]:
    """Generate `count` ML-DSA-65 signed transfers with a seeded tampered subset."""
    if count <= 0:
        return []

    priv, _ = ensure_signing_keys() if key_path is None else (Path(key_path), None)
    rng = random.Random(seed)
    accounts = [f"acc_{i:02d}" for i in range(1, 21)]
    base_ts = datetime(2026, 12, 8, 9, 0, 0, tzinfo=timezone.utc)

    tamper_count = int(round(count * tamper_rate))
    tamper_indices = set(rng.sample(range(count), k=min(tamper_count, count)))

    txs: list[dict] = []
    for idx in range(count):
        payer, payee = rng.sample(accounts, 2)
        amount = rng.randint(10, 250)
        timestamp = (base_ts + timedelta(seconds=idx)).isoformat()
        nonce = f"{seed}-{idx:04d}-{rng.randint(100000, 999999)}"
        channel_id = channel_ids[idx % len(channel_ids)]

        payload = canonicalize_payload(
            payer=payer,
            payee=payee,
            amount=amount,
            timestamp=timestamp,
            nonce=nonce,
        )
        signature = sign(payload, key_path=priv)

        tampered = idx in tamper_indices
        delivered_amount = amount + 500 if tampered else amount

        txs.append(
            {
                "id": f"tx_{idx + 1:04d}",
                "payer": payer,
                "payee": payee,
                "amount": delivered_amount,
                "original_amount": amount,
                "timestamp": timestamp,
                "nonce": nonce,
                "channel_id": channel_id,
                "signature": signature,
                "tampered": tampered,
            }
        )
    return txs


def run_transactions(
    count: int = 200,
    tamper_rate: float = 0.05,
    seed: int = 42,
    channel_handshakes: Optional[
        list[HandshakeResult] | dict[str, HandshakeResult]
    ] = None,
    db_path: str | Path = ":memory:",
) -> TxResult:
    """Execute synthetic transfers through TLS channel states and ML-DSA verification."""
    _, pub = ensure_signing_keys()


    hs_map: dict[str, HandshakeResult] = {}
    if isinstance(channel_handshakes, dict):
        hs_map = channel_handshakes
    elif isinstance(channel_handshakes, list):
        hs_map = {h.channel_id: h for h in channel_handshakes}

    txs = generate_transactions(count=count, tamper_rate=tamper_rate, seed=seed, channel_ids=tuple(hs_map) or BANKING_CHANNELS)
    ledger = Ledger(db_path=db_path, account_count=20, initial_balance=10_000)
    committed = 0
    rejected_bad_signature = 0
    failed_connection = 0
    latencies_ms: list[float] = []

    try:
        for tx in txs:
            t0 = time.perf_counter()
            channel_id = tx["channel_id"]

            # Route through active TLS channel policy: failed handshake aborts before ledger
            hs = hs_map.get(channel_id)
            if hs is not None and not hs.success:
                failed_connection += 1
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                continue

            payload = canonicalize_payload(
                payer=tx["payer"],
                payee=tx["payee"],
                amount=tx["amount"],
                timestamp=tx["timestamp"],
                nonce=tx["nonce"],
            )
            sig_bytes: bytes = tx["signature"]
            if not verify(payload, sig_bytes, pub_path=pub):
                rejected_bad_signature += 1
                ledger.record_rejected(
                    tx_id=tx["id"],
                    from_account=tx["payer"],
                    to_account=tx["payee"],
                    amount=tx["amount"],
                    signature=sig_bytes.hex(),
                    status="rejected_bad_signature",
                )
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                continue

            ok = ledger.transfer(
                tx_id=tx["id"],
                from_account=tx["payer"],
                to_account=tx["payee"],
                amount=tx["amount"],
                signature=sig_bytes.hex(),
            )
            if ok:
                committed += 1
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        avg_latency = (
            round(sum(latencies_ms) / len(latencies_ms), 3) if latencies_ms else 0.0
        )
        return TxResult(
            total=len(txs),
            committed=committed,
            rejected_bad_signature=rejected_bad_signature,
            failed_connection=failed_connection,
            ledger_balanced=ledger.is_balanced(),
            avg_latency_ms=avg_latency,
        )
    finally:
        ledger.close()


if __name__ == "__main__":
    result = run_transactions(count=200, tamper_rate=0.05)
    print(result.model_dump_json(indent=2))
