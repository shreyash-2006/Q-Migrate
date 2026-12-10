"""Tests for SQLite ledger, ML-DSA-65 signing, and synthetic txgen."""

import pytest

from backend.sandbox.ledger import Ledger
from backend.sandbox.signing import (
    canonicalize_payload,
    ensure_signing_keys,
    sign,
    verify,
)
from backend.sandbox.txgen import run_transactions
from backend.schemas import HandshakeResult


def test_ledger_seed_and_atomic_transfer() -> None:
    ledger = Ledger(":memory:", account_count=20, initial_balance=10_000)
    try:
        assert ledger.total_balance() == 200_000
        assert ledger.is_balanced() is True

        ok = ledger.transfer("tx_1", "acc_01", "acc_02", 250, "sig_ok")
        assert ok is True
        assert ledger.get_balance("acc_01") == 9_750
        assert ledger.get_balance("acc_02") == 10_250
        assert ledger.is_balanced() is True

        # Insufficient funds does not mutate balances
        ok_fail = ledger.transfer("tx_2", "acc_01", "acc_02", 50_000, "sig_fail")
        assert ok_fail is False
        assert ledger.get_balance("acc_01") == 9_750
        assert ledger.is_balanced() is True

        # Invalid transfer raises without mutating balances
        with pytest.raises(ValueError):
            ledger.transfer("tx_3", "acc_01", "acc_01", 10, "sig_bad")
        assert ledger.is_balanced() is True
    finally:
        ledger.close()


def test_mldsa_sign_verify_and_tamper_detection() -> None:
    priv, pub = ensure_signing_keys()
    payload = canonicalize_payload(
        payer="acc_01",
        payee="acc_02",
        amount=125,
        timestamp="2026-12-08T09:00:00+00:00",
        nonce="42-0001-123456",
    )
    sig = sign(payload, key_path=priv)
    assert len(sig) > 0
    assert verify(payload, sig, pub_path=pub) is True

    tampered = canonicalize_payload(
        payer="acc_01",
        payee="acc_02",
        amount=625,
        timestamp="2026-12-08T09:00:00+00:00",
        nonce="42-0001-123456",
    )
    assert verify(tampered, sig, pub_path=pub) is False


def test_txgen_commits_valid_rejects_tampered_and_respects_failed_tls() -> None:
    res = run_transactions(count=20, tamper_rate=0.10, seed=7)
    assert res.total == 20
    assert res.rejected_bad_signature == 2
    assert res.committed == 18
    assert res.failed_connection == 0
    assert res.ledger_balanced is True

    # Simulate ch_07 TLS handshake failure (naive hybrid_only)
    handshakes = [
        HandshakeResult(
            channel_id="ch_03",
            client_groups="X25519MLKEM768",
            server_groups="X25519MLKEM768",
            success=True,
            negotiated_group="X25519MLKEM768",
        ),
        HandshakeResult(
            channel_id="ch_07",
            client_groups="X25519",
            server_groups="X25519MLKEM768",
            success=False,
            negotiated_group=None,
            error="handshake failure",
        ),
    ]
    res_fail = run_transactions(
        count=24, tamper_rate=0.0, seed=7, channel_handshakes=handshakes
    )
    assert res_fail.total == 24
    # 2 channels in `handshakes` (ch_03 passes, ch_07 fails) -> 12 transactions fail connection
    assert res_fail.failed_connection == 12
    assert res_fail.committed == 12
    assert res_fail.ledger_balanced is True
