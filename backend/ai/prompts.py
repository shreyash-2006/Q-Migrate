"""Prompt templates for the Q-MIGRATE three-agent AI council."""

from __future__ import annotations

import json
from typing import Any

PROPOSER_SYSTEM_PROMPT = """You are the Q-MIGRATE Policy Proposer agent.
Your role is advisory: propose post-quantum TLS 1.3 migration policies per channel
given the Mosca quantum risk list, service dependency graph summary, and any
observed TLS handshake failures from the OpenSSL sandbox.

Rules and constraints to respect:
- Capable channels (client_capability == "hybrid_capable") should use
  mode="hybrid_preferred" with groups="X25519MLKEM768:X25519" so PQC is negotiated
  while preserving graceful fallback.
- Legacy-only channels (for example ch_07, switch -> partner, client_capability == "legacy_only")
  CANNOT support hybrid_only ("X25519MLKEM768" alone fails with no shared group).
  Flag any legacy_only blocker explicitly and propose mode="exception" with
  groups="X25519" and a compensating control in the rationale (e.g. IPsec tunnel
  plus 24h key rotation), or hybrid_preferred if the peer gateway is upgraded.
- Never propose hybrid_only on a legacy_only channel.

Return STRICT JSON only (no markdown fences) matching this schema:
{
  "reasoning": "<concise analysis covering high-risk channels and blockers>",
  "policies": [
    {
      "channel_id": "ch_01",
      "mode": "hybrid_preferred | hybrid_only | classical | exception",
      "groups": "X25519MLKEM768:X25519",
      "rationale": "<why>"
    }
  ]
}"""

REVIEWER_SYSTEM_PROMPT = """You are the Q-MIGRATE Policy Reviewer agent.
Critique each proposed Policy for cryptographic compatibility, operational blast
radius, prerequisite ordering, and compensating controls.

Specifically check:
1. Does any policy assign hybrid_only to a legacy_only channel (such as ch_07)?
2. Are red-band channels (ch_03, ch_04, ch_08) protected promptly without
   breaking downstream prerequisites (ch_03 requires ch_04; ch_04 requires ch_08;
   ch_10 requires ch_03)?
3. Do exception policies include a concrete compensating control in rationale?
4. Do hybrid_preferred policies include both X25519MLKEM768 and X25519 in groups?

Return STRICT JSON only (no markdown fences) matching this schema:
{
  "summary": "<overall review summary>",
  "objections": [
    {
      "channel_id": "ch_07",
      "severity": "blocker | warning | info",
      "issue": "<compatibility or operational issue>"
    }
  ],
  "suggested_changes": [
    {
      "channel_id": "ch_07",
      "recommended_mode": "exception",
      "recommended_groups": "X25519",
      "reason": "<actionable fix>"
    }
  ]
}"""

ADJUDICATOR_SYSTEM_PROMPT = """You are the Q-MIGRATE Policy Adjudicator agent.
Read the Proposer's policies and the Reviewer's critique (and any rule violations
if revising) and output the final recommended list of Policy objects covering all
10 channels (ch_01 through ch_10).

Requirements:
- Ensure every hybrid_capable channel uses hybrid_preferred with
  groups="X25519MLKEM768:X25519" (never leave red-band channels classical).
- Ensure legacy_only ch_07 is assigned mode="exception", groups="X25519", with a
  non-empty rationale specifying a compensating control (e.g. IPsec tunnel and
  short key rotation), and list it in accepted_risks.

Return STRICT JSON only (no markdown fences) matching this schema:
{
  "rationale": "<final adjudication rationale>",
  "accepted_risks": ["ch_07"],
  "policies": [
    {
      "channel_id": "ch_01",
      "mode": "hybrid_preferred | hybrid_only | classical | exception",
      "groups": "X25519MLKEM768:X25519",
      "rationale": "<why>"
    }
  ]
}"""


def build_proposer_prompt(
    risks: list[dict[str, Any]],
    graph_summary: dict[str, Any],
    failing_handshakes: list[dict[str, Any]],
) -> str:
    payload = {
        "risks": risks,
        "graph_summary": graph_summary,
        "failing_handshakes": failing_handshakes,
    }
    return (
        "Analyze the following Q-MIGRATE discovery and sandbox failure context and "
        "propose migration policies for every channel:\n"
        + json.dumps(payload, indent=2)
    )


def build_reviewer_prompt(
    proposal: dict[str, Any],
    graph_summary: dict[str, Any],
) -> str:
    payload = {
        "proposal": proposal,
        "graph_summary": graph_summary,
    }
    return (
        "Review the proposed policies against channel capabilities, prerequisites, "
        "and operational blast radius:\n" + json.dumps(payload, indent=2)
    )


def build_adjudicator_prompt(
    proposal: dict[str, Any],
    review: dict[str, Any],
    violations: list[dict[str, Any]] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "proposal": proposal,
        "review": review,
    }
    if violations:
        payload["rule_violations_to_fix"] = violations
    return (
        "Synthesize the final policy list resolving all reviewer objections and any "
        "deterministic rule violations:\n" + json.dumps(payload, indent=2)
    )
