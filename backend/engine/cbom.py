"""CBOM and topology loader/validator for Q-MIGRATE."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from backend.schemas import Channel, Service

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CBOM_PATH = ROOT_DIR / "data" / "cbom.json"
DEFAULT_TOPOLOGY_PATH = ROOT_DIR / "data" / "topology.json"


def load_cbom(
    path: Path | str = DEFAULT_CBOM_PATH,
    topology_path: Optional[Path | str] = None,
) -> tuple[list[Service], list[Channel]]:
    """Load and validate CBOM and topology files into typed Service and Channel lists."""
    cbom_file = Path(path)
    if cbom_file.is_dir():
        cbom_file = cbom_file / "cbom.json"

    topo_file = (
        Path(topology_path)
        if topology_path is not None
        else cbom_file.parent / "topology.json"
    )
    if not topo_file.exists():
        topo_file = DEFAULT_TOPOLOGY_PATH

    topo_raw = json.loads(topo_file.read_text(encoding="utf-8"))
    cbom_raw = json.loads(cbom_file.read_text(encoding="utf-8"))

    return parse_cbom(cbom_raw, topo_raw)


def parse_cbom(cbom_raw: dict, topo_raw: dict) -> tuple[list[Service], list[Channel]]:
    services = [Service.model_validate(s) for s in topo_raw.get("services", [])]
    service_ids = {s.id for s in services}
    if len(service_ids) != len(services):
        raise ValueError("Duplicate service ID")
    if not service_ids:
        raise ValueError("Topology must define at least one service")

    prereq_map: dict[str, list[str]] = topo_raw.get("prerequisites", {})

    channels: list[Channel] = []
    seen_channel_ids: set[str] = set()
    for comp in cbom_raw.get("components", []):
        cid = comp.get("id", "")
        if cid in seen_channel_ids:
            raise ValueError(f"Duplicate channel id in CBOM: {cid}")
        seen_channel_ids.add(cid)

        source = comp.get("source")
        target = comp.get("target")
        if source not in service_ids:
            raise ValueError(f"Channel {cid} references unknown source service: {source!r}")
        if target not in service_ids:
            raise ValueError(f"Channel {cid} references unknown target service: {target!r}")

        shelf_life = comp.get("data_shelf_life_years")
        effort = comp.get("migration_effort")
        if shelf_life is None or float(shelf_life) < 0:
            raise ValueError(
                f"Channel {cid} has invalid negative data_shelf_life_years: {shelf_life!r}"
            )
        if effort is None or int(effort) < 0:
            raise ValueError(
                f"Channel {cid} has invalid negative migration_effort: {effort!r}"
            )

        prereqs = comp.get("prerequisites")
        if prereqs is None:
            prereqs = prereq_map.get(cid, [])

        channels.append(
            Channel(
                id=cid,
                source=source,
                target=target,
                key_exchange=comp["key_exchange"],
                signature=comp["signature"],
                data_shelf_life_years=float(shelf_life),
                migration_effort=int(effort),
                client_capability=comp["client_capability"],
                prerequisites=list(prereqs),
            )
        )

    channel_ids = {c.id for c in channels}
    for ch in channels:
        for dep in ch.prerequisites:
            if dep not in channel_ids:
                raise ValueError(
                    f"Channel {ch.id} has unknown prerequisite channel: {dep!r}"
                )

    if not channels:
        raise ValueError("CBOM must contain channels")
    return services, channels
