"""Tests for the three-agent AI council and canned JSON fallbacks."""

import json

from backend.ai.council import (
    ProposalOutput,
    load_canned_input,
    run_council,
    run_proposer,
)
from backend.schemas import Policy, RuleViolation


def test_council_runs_with_canned_fallback_input_and_outputs() -> None:
    canned = load_canned_input()
    assert len(canned["risks"]) == 10
    assert canned["failing_handshakes"][0]["channel_id"] == "ch_07"

    result = run_council(use_fallback=True)
    assert result.used_fallback is True
    assert len(result.final_policies) == 10
    assert "ch_07" in result.accepted_risks

    by_id = {p.channel_id: p for p in result.final_policies}
    assert by_id["ch_07"].mode == "exception"
    assert by_id["ch_07"].groups == "X25519"
    assert by_id["ch_07"].rationale
    assert by_id["ch_04"].mode == "hybrid_preferred"
    assert "X25519MLKEM768" in by_id["ch_04"].groups


def test_proposer_retries_once_on_bad_json_then_succeeds() -> None:
    canned = load_canned_input()
    calls = {"n": 0}

    def flaky_llm(_system: str, _user: str) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            return "not valid json {{"
        return json.dumps(
            {
                "reasoning": "Recovered on retry",
                "policies": [
                    {
                        "channel_id": "ch_07",
                        "mode": "exception",
                        "groups": "X25519",
                        "rationale": "Legacy partner exception with IPsec.",
                    }
                ],
            }
        )

    out, used_fb = run_proposer(
        risks=canned["risks"],
        graph_summary=canned["graph_summary"],
        failing_handshakes=canned["failing_handshakes"],
        use_fallback=False,
        llm_caller=flaky_llm,
    )
    assert calls["n"] == 2
    assert used_fb is False
    assert isinstance(out, ProposalOutput)
    assert out.reasoning == "Recovered on retry"


def test_council_falls_back_after_second_failure_and_handles_rule_violations() -> None:
    def always_bad(_system: str, _user: str) -> str:
        return "{broken"

    def reject_non_exception_ch07(policies: list[Policy]) -> list[RuleViolation]:
        violations: list[RuleViolation] = []
        for p in policies:
            if p.channel_id == "ch_07" and p.mode == "hybrid_only":
                violations.append(
                    RuleViolation(
                        channel_id="ch_07",
                        rule_id="R1",
                        message="hybrid_only on legacy_only channel is invalid",
                    )
                )
        return violations

    res = run_council(
        validator=reject_non_exception_ch07,
        use_fallback=False,
        llm_caller=always_bad,
    )
    assert res.used_fallback is True
    assert res.violations == []
    assert len(res.final_policies) == 10
