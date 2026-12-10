"""OR-Tools CP-SAT migration optimizer and naive baseline for Q-MIGRATE."""

from __future__ import annotations

from ortools.sat.python import cp_model

from backend.schemas import Channel, MigrationPlan, MigrationStep, RiskResult

STRATEGIES = {
    'security': (80, 5, 10, 5),
    'balanced': (45, 20, 25, 10),
    'cost': (30, 50, 15, 5),
    'continuity': (30, 10, 50, 10),
}


def _greedy_fallback(
    channels: list[Channel],
    risk_map: dict[str, RiskResult],
    budget_per_phase: int,
    phases: int,
) -> MigrationPlan:
    """Greedy risk-sorted heuristic fallback if CP-SAT cannot find a solution."""
    unmigrated = [c.id for c in channels if c.client_capability == "legacy_only"]
    capable = [c for c in channels if c.client_capability != "legacy_only"]
    capable.sort(
        key=lambda c: (
            -(risk_map[c.id].risk_score if c.id in risk_map else 0.0),
            c.id,
        )
    )

    placed: dict[str, int] = {}
    phase_buckets: dict[int, list[str]] = {p: [] for p in range(1, phases + 1)}
    phase_effort: dict[int, int] = {p: 0 for p in range(1, phases + 1)}

    remaining = list(capable)
    for _ in range(len(capable) + 1):
        if not remaining:
            break
        progressed = False
        for ch in list(remaining):
            if any(dep not in placed for dep in ch.prerequisites):
                continue
            min_phase = max((placed[dep] + 1 for dep in ch.prerequisites), default=1)
            for p in range(min_phase, phases + 1):
                if phase_effort[p] + ch.migration_effort <= budget_per_phase:
                    phase_buckets[p].append(ch.id)
                    phase_effort[p] += ch.migration_effort
                    placed[ch.id] = p
                    remaining.remove(ch)
                    progressed = True
                    break
        if not progressed:
            break

    unmigrated.extend(c.id for c in remaining)
    steps = [
        MigrationStep(phase=p, channel_ids=phase_buckets[p], effort=phase_effort[p])
        for p in range(1, phases + 1)
        if phase_buckets[p]
    ]
    obj = sum(
        (risk_map[cid].risk_score if cid in risk_map else 0.0)
        * (placed[cid] if cid in placed else phases + 1)
        for cid in [c.id for c in channels]
    )
    return MigrationPlan(
        steps=steps,
        unmigrated=sorted(unmigrated),
        objective_value=round(obj, 2),
        solver_status="GREEDY_FALLBACK",
        strategy='baseline',
    )


def optimize(
    channels: list[Channel],
    risks: list[RiskResult],
    budget_per_phase: int = 6,
    phases: int = 4,
    strategy: str = 'balanced',
    latency_overhead: dict[str, float] | None = None,
    blocked_channels: set[str] | None = None,
) -> MigrationPlan:
    """Compute optimal phased migration schedule with OR-Tools CP-SAT."""
    if strategy not in STRATEGIES:
        raise ValueError('Unknown migration strategy')
    blocked_channels = blocked_channels or set()
    channels = [c.model_copy(update={'client_capability': 'legacy_only'}) if c.id in blocked_channels else c for c in channels]
    risk_map = {r.channel_id: r for r in risks}
    channel_map = {c.id: c for c in channels}

    model = cp_model.CpModel()
    phase_range = range(1, phases + 1)

    x: dict[tuple[str, int], cp_model.IntVar] = {}
    unmigrated: dict[str, cp_model.IntVar] = {}
    phase_expr: dict[str, cp_model.LinearExpr] = {}

    for ch in channels:
        unmigrated[ch.id] = model.NewBoolVar(f"unmigrated_{ch.id}")
        for p in phase_range:
            x[(ch.id, p)] = model.NewBoolVar(f"x_{ch.id}_p{p}")

        # Each channel is either migrated in exactly one phase or left unmigrated
        model.Add(
            sum(x[(ch.id, p)] for p in phase_range) + unmigrated[ch.id] == 1
        )

        # Legacy-only channels stay unmigrated (accepted-risk exception)
        if ch.client_capability == "legacy_only":
            model.Add(unmigrated[ch.id] == 1)

        # Effective phase: 1..phases when migrated, (phases + 1) when unmigrated
        phase_expr[ch.id] = sum(p * x[(ch.id, p)] for p in phase_range) + (
            phases + 1
        ) * unmigrated[ch.id]

    # Per-phase effort budget
    for p in phase_range:
        model.Add(
            sum(ch.migration_effort * x[(ch.id, p)] for ch in channels)
            <= budget_per_phase
        )

    # Prerequisite ordering: if c requires d, d must be migrated whenever c is,
    # and phase(c) >= phase(d)
    for ch in channels:
        for dep_id in ch.prerequisites:
            if dep_id not in channel_map:
                continue
            model.Add(unmigrated[dep_id] <= unmigrated[ch.id])
            model.Add(phase_expr[ch.id] >= phase_expr[dep_id] + 1).OnlyEnforceIf(unmigrated[ch.id].Not())

    # Normalize the scheduling terms to approximately 0..10000.
    # Coverage dominates secondary preferences: never drop a feasible migration
    # merely to improve effort smoothing or latency.
    wr, we, wd, wl = STRATEGIES[strategy]
    total_risk = max(1.0, sum(r.risk_score for r in risks))
    blast = {c.id: max(1, round(100 * risk_map[c.id].blast_radius)) if c.id in risk_map else 1 for c in channels}
    total_blast = max(1, sum(blast.values()))
    peak_effort = model.NewIntVar(0, budget_per_phase, "peak_effort")
    peak_blast = model.NewIntVar(0, total_blast, "peak_blast")
    for p in phase_range:
        model.Add(peak_effort >= sum(c.migration_effort * x[c.id, p] for c in channels))
        model.Add(peak_blast >= sum(blast[c.id] * x[c.id, p] for c in channels))
    risk_terms = [max(1, round(10000 * risk_map[c.id].risk_score / (total_risk * (phases + 1)))) * phase_expr[c.id]
                  for c in channels if c.id in risk_map]
    overhead = latency_overhead or {}
    total_latency = max(1.0, sum(max(0.0, overhead.get(c.id, 0.0)) for c in channels))
    latency_terms = [round(10000 * max(0.0, overhead.get(c.id, 0.0)) / total_latency) * (1 - unmigrated[c.id]) for c in channels]
    secondary = (wr * sum(risk_terms)
                 + we * round(10000 / max(1, budget_per_phase)) * peak_effort
                 + wd * round(10000 / total_blast) * peak_blast
                 + wl * sum(latency_terms))
    coverage_penalty = 2_000_000 + 100 * len(channels) * (phases + 1)
    model.Minimize(coverage_penalty * sum(unmigrated.values()) + secondary)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10.0
    status = solver.Solve(model)
    status_name = solver.StatusName(status)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return _greedy_fallback(channels, risk_map, budget_per_phase, phases)

    steps: list[MigrationStep] = []
    for p in phase_range:
        cids = [ch.id for ch in channels if solver.Value(x[(ch.id, p)]) == 1]
        effort = sum(channel_map[cid].migration_effort for cid in cids)
        if cids:
            steps.append(MigrationStep(phase=p, channel_ids=cids, effort=effort))

    unmigrated_list = [
        ch.id for ch in channels if solver.Value(unmigrated[ch.id]) == 1
    ]
    return MigrationPlan(
        steps=steps,
        unmigrated=unmigrated_list,
        objective_value=round(sum(risk_map[c.id].risk_score * solver.Value(phase_expr[c.id]) for c in channels if c.id in risk_map), 2),
        strategy=strategy,
        solver_status=status_name,
    )


def naive_plan(channels: list[Channel]) -> MigrationPlan:
    """Naive baseline: migrate every channel in ID order at once, ignoring constraints."""
    ordered = sorted(channels, key=lambda c: c.id)
    total_effort = sum(c.migration_effort for c in ordered)
    return MigrationPlan(
        steps=[
            MigrationStep(
                phase=1,
                channel_ids=[c.id for c in ordered],
                effort=total_effort,
            )
        ],
        unmigrated=[],
        objective_value=0.0,
        solver_status="NAIVE_UNCONSTRAINED",
    )
