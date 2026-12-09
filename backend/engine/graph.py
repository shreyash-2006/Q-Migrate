"""NetworkX service dependency graph and blast radius analysis."""

from __future__ import annotations

import networkx as nx

from backend.schemas import Channel, Service


def build_graph(services: list[Service], channels: list[Channel]) -> nx.DiGraph:
    """Build directed service graph (`u -> v`) with criticality and channel attributes."""
    graph = nx.DiGraph()
    for svc in services:
        graph.add_node(
            svc.id,
            name=svc.name,
            criticality=svc.criticality,
            real_container=svc.real_container,
        )
    for ch in channels:
        graph.add_edge(
            ch.source,
            ch.target,
            channel_id=ch.id,
            key_exchange=ch.key_exchange,
            signature=ch.signature,
            data_shelf_life_years=ch.data_shelf_life_years,
            migration_effort=ch.migration_effort,
            client_capability=ch.client_capability,
            prerequisites=list(ch.prerequisites),
        )
    return graph


def _find_edge_by_channel(graph: nx.DiGraph, channel_id: str) -> tuple[str, str]:
    for u, v, data in graph.edges(data=True):
        if data.get("channel_id") == channel_id:
            return u, v
    raise KeyError(f"Channel not found in graph: {channel_id}")


def blast_radius_details(graph: nx.DiGraph, channel_id: str) -> tuple[list[str], float]:
    """Return sorted affected service IDs and normalized blast radius in [0, 1]."""
    u, v = _find_edge_by_channel(graph, channel_id)
    affected = {v} | nx.ancestors(graph, u) | {u}
    total_crit = sum(
        int(data.get("criticality", 1)) for _, data in graph.nodes(data=True)
    )
    if total_crit <= 0:
        return sorted(affected), 0.0
    affected_crit = sum(int(graph.nodes[n].get("criticality", 1)) for n in affected)
    return sorted(affected), affected_crit / total_crit


def blast_radius(graph: nx.DiGraph, channel_id: str) -> float:
    """Compute normalized criticality-weighted blast radius for `channel_id`."""
    _, score = blast_radius_details(graph, channel_id)
    return score


def dependency_order(graph: nx.DiGraph) -> list[str]:
    """Return a topological migration order over the channel prerequisite DAG."""
    dag = nx.DiGraph()
    for _, _, data in graph.edges(data=True):
        cid = data["channel_id"]
        dag.add_node(cid)
    for _, _, data in graph.edges(data=True):
        cid = data["channel_id"]
        for prereq in data.get("prerequisites", []):
            if prereq not in dag:
                raise ValueError(f"Unknown prerequisite {prereq!r} for {cid}")
            # Edge prereq -> cid means prereq must come before cid
            dag.add_edge(prereq, cid)

    if not nx.is_directed_acyclic_graph(dag):
        raise ValueError("Cycle detected in channel prerequisite graph")
    return list(nx.topological_sort(dag))


def reachable_from(graph: nx.DiGraph, service_id: str) -> set[str]:
    """Return all downstream services reachable from `service_id`."""
    if service_id not in graph:
        raise KeyError(f"Unknown service_id: {service_id}")
    return set(nx.descendants(graph, service_id))
