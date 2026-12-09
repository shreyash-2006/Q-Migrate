"""Tests for PQC TLS sandbox runner and three handshake experiments."""

import json
from pathlib import Path

from backend.sandbox.runner import (
    RESULTS_DIR,
    parse_s_client_output,
    run_handshake,
    run_three_experiments,
)


def test_parse_s_client_output_hybrid() -> None:
    stdout = "Negotiated TLS1.3 group: X25519MLKEM768\nNew, TLSv1.3, Cipher is TLS_AES_256_GCM_SHA384\n"
    ok, group, err = parse_s_client_output(0, stdout, "")
    assert ok is True
    assert group == "X25519MLKEM768"
    assert err is None


def test_parse_s_client_output_classical_peer_temp_key() -> None:
    stdout = "Peer Temp Key: X25519, 253 bits\nNew, TLSv1.3, Cipher is TLS_AES_256_GCM_SHA384\n"
    ok, group, err = parse_s_client_output(0, stdout, "")
    assert ok is True
    assert group == "X25519"
    assert err is None


def test_parse_s_client_output_failure() -> None:
    stdout = "Negotiated TLS1.3 group: <NULL>\nNew, (NONE), Cipher is (NONE)\n"
    stderr = "E07D0000:error:0A000410:SSL routines:ssl3_read_bytes:ssl/tls alert handshake failure"
    ok, group, err = parse_s_client_output(1, stdout, stderr)
    assert ok is False
    assert group is None
    assert err is not None and "handshake failure" in err.lower()


def test_real_three_handshakes_and_saved_results(tmp_path: Path) -> None:
    experiments = run_three_experiments(output_dir=tmp_path, mode="local")

    assert experiments["classical"]["result"]["success"] is True
    assert experiments["classical"]["result"]["negotiated_group"] == "X25519"

    assert experiments["hybrid"]["result"]["success"] is True
    assert experiments["hybrid"]["result"]["negotiated_group"] == "X25519MLKEM768"

    assert experiments["naive_failure"]["result"]["channel_id"] == "ch_07"
    assert experiments["naive_failure"]["result"]["success"] is False
    assert experiments["naive_failure"]["result"]["negotiated_group"] is None

    for fname in (
        "exp1_classical.json",
        "exp2_hybrid.json",
        "exp3_naive_failure.json",
        "handshake_experiments.json",
    ):
        assert (tmp_path / fname).exists()
        assert (RESULTS_DIR / fname).exists()
        parsed = json.loads((RESULTS_DIR / fname).read_text(encoding="utf-8"))
        assert parsed


def test_optimized_policy_hybrid_preferred_for_legacy_and_capable() -> None:
    # Capable peer negotiates X25519MLKEM768
    capable = run_handshake(
        channel_id="ch_03",
        client_groups="X25519MLKEM768:X25519",
        server_target="switch:8443",
        server_groups="X25519MLKEM768:X25519",
        cert_mode="pq",
        mode="local",
    )
    assert capable.success is True
    assert capable.negotiated_group == "X25519MLKEM768"

    # Legacy partner exception keeps X25519 and succeeds
    legacy_exception = run_handshake(
        channel_id="ch_07",
        client_groups="X25519",
        server_target="partner:8443",
        server_groups="X25519",
        cert_mode="classical",
        mode="local",
    )
    assert legacy_exception.success is True
    assert legacy_exception.negotiated_group == "X25519"
