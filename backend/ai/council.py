"""Three-agent AI council (Proposer, Reviewer, Adjudicator) for Q-MIGRATE."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, Field

from backend.ai.prompts import (
    ADJUDICATOR_SYSTEM_PROMPT,
    PROPOSER_SYSTEM_PROMPT,
    REVIEWER_SYSTEM_PROMPT,
    build_adjudicator_prompt,
    build_proposer_prompt,
    build_reviewer_prompt,
)
from backend.schemas import HandshakeResult, Policy, RiskResult, RuleViolation

FALLBACK_DIR = Path(__file__).resolve().parent / "fallbacks"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"

T = TypeVar("T", bound=BaseModel)


class ProposalOutput(BaseModel):
    reasoning: str
    policies: list[Policy]


class ReviewObjection(BaseModel):
    channel_id: str
    severity: Literal["blocker", "warning", "info"]
    issue: str


class SuggestedChange(BaseModel):
    channel_id: str
    recommended_mode: Literal["classical", "hybrid_preferred", "hybrid_only", "exception"]
    recommended_groups: str
    reason: str


class ReviewOutput(BaseModel):
    summary: str
    objections: list[ReviewObjection] = Field(default_factory=list)
    suggested_changes: list[SuggestedChange] = Field(default_factory=list)


class AdjudicationOutput(BaseModel):
    rationale: str
    accepted_risks: list[str] = Field(default_factory=list)
    policies: list[Policy]


class CouncilResult(BaseModel):
    proposal: ProposalOutput
    review: ReviewOutput
    final_policies: list[Policy]
    violations: list[RuleViolation] = Field(default_factory=list)
    used_fallback: bool = False
    adjudication_rationale: str = ""
    accepted_risks: list[str] = Field(default_factory=list)


def load_canned_input(
    path: Path | str = FALLBACK_DIR / "input_context.json",
) -> dict[str, Any]:
    """Load canned fallback JSON input (risks, graph summary, failing handshakes)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    # Validate embedded schemas so malformed fixtures fail fast
    data["risks"] = [RiskResult.model_validate(r).model_dump() for r in data["risks"]]
    data["failing_handshakes"] = [
        HandshakeResult.model_validate(h).model_dump()
        for h in data.get("failing_handshakes", [])
    ]
    return data


def load_fallback_json(filename: str, schema_cls: Type[T]) -> T:
    """Load and validate a canned fallback JSON file from `backend/ai/fallbacks/`."""
    raw = (FALLBACK_DIR / filename).read_text(encoding="utf-8")
    return schema_cls.model_validate_json(raw)


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


def _invoke_anthropic(system_prompt: str, user_prompt: str) -> str:
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured")
    if not model:
        raise RuntimeError("LLM_MODEL is not configured")

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body = {
        "model": model,
        "max_tokens": 2048,
        "temperature": 0.0,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(ANTHROPIC_API_URL, headers=headers, json=body)
        resp.raise_for_status()
        payload = resp.json()
    content_blocks = payload.get("content", [])
    text_parts = [
        blk.get("text", "")
        for blk in content_blocks
        if isinstance(blk, dict) and blk.get("type") == "text"
    ]
    return "\n".join(text_parts).strip()


def _call_agent_with_fallback(
    system_prompt: str,
    user_prompt: str,
    schema_cls: Type[T],
    fallback_filename: str,
    use_fallback: bool = False,
    llm_caller: Optional[Callable[[str, str], str]] = None,
) -> tuple[T, bool]:
    """Call an LLM agent with 1 retry on parse/API failure, then fallback JSON."""
    has_api = bool(os.getenv("ANTHROPIC_API_KEY", "").strip()) and bool(
        os.getenv("LLM_MODEL", "").strip()
    )
    if use_fallback or (llm_caller is None and not has_api):
        return load_fallback_json(fallback_filename, schema_cls), True

    caller = llm_caller or _invoke_anthropic
    prompt_to_send = user_prompt
    for attempt in range(2):
        try:
            raw_reply = caller(system_prompt, prompt_to_send)
            cleaned = _strip_json_fences(raw_reply)
            return schema_cls.model_validate_json(cleaned), False
        except Exception as exc:
            if attempt == 0:
                prompt_to_send = (
                    f"{user_prompt}\n\nPrevious response failed JSON/schema validation "
                    f"({exc}). Return ONLY valid JSON matching the exact schema."
                )
            else:
                break

    return load_fallback_json(fallback_filename, schema_cls), True


def deterministic_default_policies(graph_summary: dict[str, Any]) -> list[Policy]:
    """Safe deterministic policy fallback when council output violates rules."""
    channels = graph_summary.get("channels", [])
    policies: list[Policy] = []
    for ch in channels:
        cid = ch["id"]
        cap = ch.get("client_capability", "hybrid_capable")
        if cap == "legacy_only":
            policies.append(
                Policy(
                    channel_id=cid,
                    mode="exception",
                    groups="X25519",
                    rationale=(
                        "Deterministic fallback: legacy_only peer keeps X25519 with "
                        "compensating IPsec tunnel and 24h key rotation."
                    ),
                )
            )
        else:
            policies.append(
                Policy(
                    channel_id=cid,
                    mode="hybrid_preferred",
                    groups="X25519MLKEM768:X25519",
                    rationale="Deterministic fallback: hybrid_preferred for hybrid_capable peer.",
                )
            )
    if not policies:
        return load_fallback_json("adjudicator.json", AdjudicationOutput).policies
    return policies


def run_proposer(
    risks: list[RiskResult] | list[dict[str, Any]],
    graph_summary: dict[str, Any],
    failing_handshakes: list[HandshakeResult] | list[dict[str, Any]],
    use_fallback: bool = False,
    llm_caller: Optional[Callable[[str, str], str]] = None,
) -> tuple[ProposalOutput, bool]:
    risk_dicts = [
        r.model_dump() if isinstance(r, BaseModel) else r for r in risks
    ]
    hs_dicts = [
        h.model_dump() if isinstance(h, BaseModel) else h
        for h in failing_handshakes
    ]
    prompt = build_proposer_prompt(risk_dicts, graph_summary, hs_dicts)
    return _call_agent_with_fallback(
        system_prompt=PROPOSER_SYSTEM_PROMPT,
        user_prompt=prompt,
        schema_cls=ProposalOutput,
        fallback_filename="proposer.json",
        use_fallback=use_fallback,
        llm_caller=llm_caller,
    )


def run_reviewer(
    proposal: ProposalOutput,
    graph_summary: dict[str, Any],
    use_fallback: bool = False,
    llm_caller: Optional[Callable[[str, str], str]] = None,
) -> tuple[ReviewOutput, bool]:
    prompt = build_reviewer_prompt(proposal.model_dump(), graph_summary)
    return _call_agent_with_fallback(
        system_prompt=REVIEWER_SYSTEM_PROMPT,
        user_prompt=prompt,
        schema_cls=ReviewOutput,
        fallback_filename="reviewer.json",
        use_fallback=use_fallback,
        llm_caller=llm_caller,
    )


def run_adjudicator(
    proposal: ProposalOutput,
    review: ReviewOutput,
    violations: Optional[list[RuleViolation]] = None,
    use_fallback: bool = False,
    llm_caller: Optional[Callable[[str, str], str]] = None,
) -> tuple[AdjudicationOutput, bool]:
    v_dicts = [v.model_dump() for v in violations] if violations else None
    prompt = build_adjudicator_prompt(
        proposal.model_dump(), review.model_dump(), violations=v_dicts
    )
    return _call_agent_with_fallback(
        system_prompt=ADJUDICATOR_SYSTEM_PROMPT,
        user_prompt=prompt,
        schema_cls=AdjudicationOutput,
        fallback_filename="adjudicator.json",
        use_fallback=use_fallback,
        llm_caller=llm_caller,
    )


def run_council(
    risks: Optional[list[RiskResult] | list[dict[str, Any]]] = None,
    graph_summary: Optional[dict[str, Any]] = None,
    failing_handshakes: Optional[
        list[HandshakeResult] | list[dict[str, Any]]
    ] = None,
    validator: Optional[Callable[[list[Policy]], list[RuleViolation]]] = None,
    use_fallback: bool = False,
    llm_caller: Optional[Callable[[str, str], str]] = None,
) -> CouncilResult:
    """Run Proposer -> Reviewer -> Adjudicator using real LLM or canned fallback JSON."""
    if risks is None or graph_summary is None or failing_handshakes is None:
        canned = load_canned_input()
        risks = canned["risks"] if risks is None else risks
        graph_summary = (
            canned["graph_summary"] if graph_summary is None else graph_summary
        )
        failing_handshakes = (
            canned["failing_handshakes"]
            if failing_handshakes is None
            else failing_handshakes
        )

    proposal, fb_prop = run_proposer(
        risks=risks,
        graph_summary=graph_summary,
        failing_handshakes=failing_handshakes,
        use_fallback=use_fallback,
        llm_caller=llm_caller,
    )
    review, fb_rev = run_reviewer(
        proposal=proposal,
        graph_summary=graph_summary,
        use_fallback=use_fallback,
        llm_caller=llm_caller,
    )
    adjudication, fb_adj = run_adjudicator(
        proposal=proposal,
        review=review,
        violations=None,
        use_fallback=use_fallback,
        llm_caller=llm_caller,
    )

    if (fb_prop or fb_rev or fb_adj) and graph_summary.get('custom_inventory'):
        defaults = deterministic_default_policies(graph_summary)
        proposal = ProposalOutput(reasoning='Inventory-specific deterministic compatibility fallback.', policies=defaults)
        objections = []
        changes = []
        failed_ids = {h.channel_id if isinstance(h, HandshakeResult) else h["channel_id"] for h in failing_handshakes}
        for channel in graph_summary["channels"]:
            cid = channel["id"]
            if channel["client_capability"] == "legacy_only":
                evidence = "Naive handshake failed; " if cid in failed_ids else ""
                objections.append(ReviewObjection(channel_id=cid, severity="warning",
                    issue=evidence + "Declared legacy client cannot negotiate hybrid key exchange; classical exposure remains."))
                changes.append(SuggestedChange(channel_id=cid, recommended_mode="exception",
                    recommended_groups="X25519", reason="Retain compatibility exception and arrange partner upgrade; reassess residual quantum risk."))
            elif cid in failed_ids:
                objections.append(ReviewObjection(channel_id=cid, severity="blocker",
                    issue="Naive handshake failed despite declared hybrid capability; investigate before rollout."))
                changes.append(SuggestedChange(channel_id=cid, recommended_mode="hybrid_preferred",
                    recommended_groups="X25519MLKEM768:X25519", reason="Test hybrid-preferred negotiation in the sandbox before committing migration."))
            if channel.get("prerequisites"):
                deps = ", ".join(channel["prerequisites"])
                objections.append(ReviewObjection(channel_id=cid, severity="info",
                    issue=f"Migration depends on {deps}; enforce prerequisite ordering."))
        review = ReviewOutput(summary="Deterministic review of declared compatibility, naive handshake failures and migration prerequisites.",
                              objections=objections, suggested_changes=changes)
        adjudication = AdjudicationOutput(rationale='Deterministic fallback based on active inventory, not live LLM output.', policies=defaults, accepted_risks=[p.channel_id for p in defaults if p.mode == 'exception'])
    final_policies = adjudication.policies
    violations: list[RuleViolation] = []
    if validator is not None:
        violations = validator(final_policies)
        if violations:
            revised, fb_rev2 = run_adjudicator(
                proposal=proposal,
                review=review,
                violations=violations,
                use_fallback=use_fallback,
                llm_caller=llm_caller,
            )
            fb_adj = fb_adj or fb_rev2
            final_policies = revised.policies
            violations = validator(final_policies)
            if violations:
                final_policies = deterministic_default_policies(graph_summary)
                violations = validator(final_policies)

    return CouncilResult(
        proposal=proposal,
        review=review,
        final_policies=final_policies,
        violations=violations,
        used_fallback=fb_prop or fb_rev or fb_adj,
        adjudication_rationale=adjudication.rationale,
        accepted_risks=adjudication.accepted_risks,
    )


if __name__ == "__main__":
    result = run_council(use_fallback=True)
    print(result.model_dump_json(indent=2))
