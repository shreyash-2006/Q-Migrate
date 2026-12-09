"""ML-DSA-65 transaction payload canonicalization, signing, and verification."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parents[2]
CERT_DIR = ROOT_DIR / "sandbox" / "certs"
DEFAULT_PRIV_KEY = CERT_DIR / "tx_signing.key"
DEFAULT_PUB_KEY = CERT_DIR / "tx_signing.pub"


def _find_openssl() -> str:
    found = shutil.which("openssl")
    if found:
        return found
    raise FileNotFoundError("OpenSSL binary not found in PATH")


def ensure_signing_keys(
    priv_path: Path | str = DEFAULT_PRIV_KEY,
    pub_path: Path | str = DEFAULT_PUB_KEY,
) -> tuple[Path, Path]:
    """Ensure an ML-DSA-65 keypair exists for transaction signing."""
    priv = Path(priv_path)
    pub = Path(pub_path)
    priv.parent.mkdir(parents=True, exist_ok=True)
    pub.parent.mkdir(parents=True, exist_ok=True)

    openssl_bin = _find_openssl()
    if not priv.exists():
        subprocess.run(
            [openssl_bin, "genpkey", "-algorithm", "ML-DSA-65", "-out", str(priv)],
            check=True,
            capture_output=True,
        )
    if not pub.exists():
        subprocess.run(
            [openssl_bin, "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
            check=True,
            capture_output=True,
        )
    return priv, pub


def canonicalize_payload(
    payer: str,
    payee: str,
    amount: int | float,
    timestamp: str,
    nonce: str,
) -> bytes:
    """Return canonical sorted-key JSON bytes for a banking transfer."""
    body = {
        "payer": payer,
        "payee": payee,
        "amount": amount,
        "timestamp": timestamp,
        "nonce": nonce,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(payload: bytes, key_path: Optional[Path | str] = None) -> bytes:
    """Sign raw `payload` bytes using OpenSSL `pkeyutl -sign -rawin` (ML-DSA-65)."""
    openssl_bin = _find_openssl()
    if key_path is None:
        priv, _ = ensure_signing_keys()
    else:
        priv = Path(key_path)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_file = tmp / "payload.bin"
        sig_file = tmp / "payload.sig"
        in_file.write_bytes(payload)
        subprocess.run(
            [
                openssl_bin,
                "pkeyutl",
                "-sign",
                "-inkey",
                str(priv),
                "-rawin",
                "-in",
                str(in_file),
                "-out",
                str(sig_file),
            ],
            check=True,
            capture_output=True,
        )
        return sig_file.read_bytes()


def verify(
    payload: bytes,
    sig: bytes,
    pub_path: Optional[Path | str] = None,
) -> bool:
    """Verify an ML-DSA-65 signature via OpenSSL `pkeyutl -verify -rawin`."""
    if not sig:
        return False
    openssl_bin = _find_openssl()
    if pub_path is None:
        _, pub = ensure_signing_keys()
    else:
        pub = Path(pub_path)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_file = tmp / "payload.bin"
        sig_file = tmp / "payload.sig"
        in_file.write_bytes(payload)
        sig_file.write_bytes(sig)
        proc = subprocess.run(
            [
                openssl_bin,
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                str(pub),
                "-rawin",
                "-in",
                str(in_file),
                "-sigfile",
                str(sig_file),
            ],
            capture_output=True,
            text=True,
        )
        return (
            proc.returncode == 0
            and "Signature Verified Successfully" in proc.stdout
        )
