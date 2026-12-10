"""Deterministic compatibility rules engine (R1-R5) for Q-MIGRATE."""

from __future__ import annotations

from typing import Optional

from backend.schemas import Channel, MigrationPlan, Policy, RiskResult, RuleViolation

COMPENSATING_KEYWORDS = (
    "ipsec",
    "tunnel",
    "rotation",
    "compensat",
    "vpn",
    "wrapper",
    "mtls",
    "proxy",
    "gateway",
)


def validate_policy(
    policy: Policy,
    channel: Channel,
    risk: Optional[RiskResult] = None,
    all_policies: Optional[dict[str, Policy]] = None,
) -> list[RuleViolation]:
    """Validate a single channel Policy against rules R1-R5."""
    violations: list[RuleViolation] = []

    # R1: hybrid_only on a legacy_only channel fails TLS handshake
    if policy.mode == "hybrid_only" and channel.client_capability == "legacy_only":
        violations.append(
            RuleViolation(
                channel_id=channel.id,
                rule_id="R1",
                message=(
                    f"hybrid_only on legacy_only channel {channel.id} "
                    f"({channel.source} -> {channel.target}) will fail TLS handshake."
                ),
            )
        )

    # R2: classical on a red-band channel is a warning-level violation
    if policy.mode == "classical" and risk is not None and risk.band == "red":
        violations.append(
            RuleViolation(
                channel_id=channel.id,
                rule_id="R2",
                message=(
                    f"[WARNING] classical policy leaves red-band channel {channel.id} "
                    f"(risk={risk.risk_score}) vulnerable to harvest-now-decrypt-later."
                ),
            )
        )

    # R3: hybrid_preferred requires both X25519MLKEM768 and X25519
    if policy.mode == "hybrid_preferred":
        groups_tokens = {g.strip() for g in policy.groups.split(":") if g.strip()}
        if not ({"X25519MLKEM768", "X25519"}.issubset(groups_tokens)):
            violations.append(
                RuleViolation(
                    channel_id=channel.id,
                    rule_id="R3",
                    message=(
                        f"hybrid_preferred on {channel.id} requires groups containing "
                        f"both X25519MLKEM768 and X25519 (got {policy.groups!r})."
                    ),
                )
            )

    # R4 (policy-level check when full policy map is available)
    if all_policies is not None and policy.mode in ("hybrid_preferred", "hybrid_only"):
        for dep_id in channel.prerequisites:
            dep_policy = all_policies.get(dep_id)
            if dep_policy is None or dep_policy.mode not in (
                "hybrid_preferred",
                "hybrid_only",
                "exception",
            ):
                violations.append(
                    RuleViolation(
                        channel_id=channel.id,
                        rule_id="R4",
                        message=(
                            f"Channel {channel.id} cannot move to {policy.mode} before "
                            f"prerequisite {dep_id} is migrated or excepted."
                        ),
                    )
                )

    # R5: exception requires non-empty rationale with compensating control noted
    if policy.mode == "exception":
        rationale_clean = policy.rationale.strip()
        lower = rationale_clean.lower()
        has_control = any(kw in lower for kw in COMPENSATING_KEYWORDS)
        if not rationale_clean or not has_control:
            violations.append(
                RuleViolation(
                    channel_id=channel.id,
                    rule_id="R5",
                    message=(
                        f"exception on {channel.id} requires a non-empty rationale "
                        "noting a compensating control (e.g. IPsec tunnel or key rotation)."
                    ),
                )
            )

    return violations


def validate_policies(
    policies: list[Policy],
    channels: list[Channel],
    risks: Optional[list[RiskResult]] = None,
) -> list[RuleViolation]:
    """Validate a full policy list against all channels and optional risk results."""
    channel_map = {c.id: c for c in channels}
    risk_map = {r.channel_id: r for r in risks} if risks else {}
    policy_map = {p.channel_id: p for p in policies}

    violations: list[RuleViolation] = []
    for p in policies:
        ch = channel_map.get(p.channel_id)
        if ch is None:
            violations.append(
                RuleViolation(
                    channel_id=p.channel_id,
                    rule_id="R0",
                    message=f"Policy references unknown channel_id {p.channel_id!r}.",
                )
            )
            continue
        violations.extend(
            validate_policy(
                policy=p,
                channel=ch,
                risk=risk_map.get(p.channel_id),
                all_policies=policy_map,
            )
        )
    return violations


def validate_plan(plan: MigrationPlan, channels: list[Channel]) -> list[RuleViolation]:
    """Check prerequisite ordering (R4) and legacy compatibility (R1) across phases."""
    channel_map = {c.id: c for c in channels}
    phase_of: dict[str, int] = {}
    for step in plan.steps:
        for cid in step.channel_ids:
            phase_of[cid] = step.phase

    unmigrated_set = set(plan.unmigrated)
    violations: list[RuleViolation] = []

    for cid, phase in phase_of.items():
        ch = channel_map.get(cid)
        if ch is None:
            continue
        if ch.client_capability == "legacy_only":
            violations.append(
                RuleViolation(
                    channel_id=cid,
                    rule_id="R1",
                    message=(
                        f"legacy_only channel {cid} was scheduled in phase {phase} "
                        "without an exception."
                    ),
                )
            )
        for dep_id in ch.prerequisites:
            dep_phase = phase_of.get(dep_id)
            if dep_phase is None:
                if dep_id not in unmigrated_set:
                    violations.append(
                        RuleViolation(
                            channel_id=cid,
                            rule_id="R4",
                            message=(
                                f"Channel {cid} (phase {phase}) depends on {dep_id}, "
                                "which is neither migrated nor in accepted-risk/unmigrated."
                            ),
                        )
                    )
                else:
                    violations.append(
                        RuleViolation(
                            channel_id=cid,
                            rule_id="R4",
                            message=(
                                f"Channel {cid} (phase {phase}) cannot migrate while "
                                f"prerequisite {dep_id} remains unmigrated."
                            ),
                        )
                    )
            elif phase <= dep_phase:
                violations.append(
                    RuleViolation(
                        channel_id=cid,
                        rule_id="R4",
                        message=(
                            f"Channel {cid} scheduled in phase {phase} before or in the same phase as "
                            f"prerequisite {dep_id} (phase {dep_phase})."
                        ),
                    )
                )

    return violations
