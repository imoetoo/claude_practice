"""Mutable incident store: the agent's beliefs about suspected fires.

Day-1 warm-up: the dataclass and signatures ship; you implement the bodies to
the contracts in the docstrings below (acceptance scenarios STORE-I* in
features/incidents.feature). Unlike reports, incidents are revised as evidence
accrues: `update` merges new belief, `link` attaches supporting reports,
`close` retires an incident with a reason. The simulator never sees this store;
it is pure participant memory. Keep the store a dict.

`path` is a write-only JSON log for debugging: the constructor clears it (each
session starts fresh) and every mutation rewrites it. It is never read back.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

# Belief lifecycle.
STATUS_OPEN = "open"
STATUS_CLOSED = "closed"

# Structural fields with their own dedicated mutator (the constructor, `link`,
# or the `tick` param) - never settable through the generic **fields kwargs on
# open()/update(), so a caller can't silently clobber identity/audit state
# while adding an ordinary belief field like `severity`.
_PROTECTED_ON_OPEN = frozenset({"incident_id", "status", "created_tick", "updated_tick", "report_ids"})
_PROTECTED_ON_UPDATE = frozenset({"incident_id", "report_ids", "created_tick", "updated_tick"})


@dataclass
class Incident:
    """The minimal starting belief. Fields you discover as evidence accrues
    (building_id, severity, headcount, contradiction, close_reason, a
    confidence/belief-strength of your own design, ...) are deliberately absent -
    add them when a scenario forces your hand. `open` and `update` take **fields,
    so the belief grows without changing their signatures."""

    incident_id: str
    incident_type: str
    coords: tuple[float, float]
    status: str = STATUS_OPEN
    report_ids: list[str] = field(default_factory=list)
    created_tick: int = 0
    updated_tick: int = 0


class IncidentStore:
    def __init__(self, path: Path | None = None):
        # `_seq` backs fresh ids ("inc-1", "inc-2", ...).
        self._by_id: dict[str, Incident] = {}
        self._seq = 0
        self._path = path  # write-only debug log; clear it here if it exists
        self._log()

    def _log(self) -> None:
        if self._path is not None:
            rows = [vars(i) for i in self._by_id.values()]
            self._path.write_text(json.dumps(rows, indent=2, default=str))

    def open(
        self,
        incident_type: str,
        coords: tuple[float, float],
        tick: int,
        building_id: str | None = None,
        **fields,
    ) -> Incident:
        """Create a new incident with a fresh unique id, status open, and
        created/updated tick = tick (STORE-I1). Extra belief fields (severity,
        headcount, ...) arrive as kwargs. Log. Return it."""
        self._seq += 1
        incident = Incident(
            incident_id=f"inc-{self._seq}",
            incident_type=incident_type,
            coords=coords,
            status=STATUS_OPEN,
            created_tick=tick,
            updated_tick=tick,
        )
        if building_id is not None:
            incident.building_id = building_id
        for name, value in fields.items():
            if name in _PROTECTED_ON_OPEN:
                raise ValueError(f"{name!r} is set by open() itself, not a belief field")
            setattr(incident, name, value)
        self._by_id[incident.incident_id] = incident
        self._log()
        return incident

    def get(self, incident_id: str) -> Incident | None:
        """Return the incident, or None (STORE-I1)."""
        return self._by_id.get(incident_id)

    def all(self) -> list[Incident]:
        """All incidents."""
        return list(self._by_id.values())

    def find(
        self,
        near: tuple[float, float] | None = None,
        radius: float | None = None,
        incident_type: str | None = None,
        status: str | None = STATUS_OPEN,
    ) -> list[Incident]:
        """Incidents matching an optional status (default open; status=None
        matches any), an optional incident_type, and an optional spatial window
        (near+radius together), sorted NEAREST FIRST when `near` is given
        (STORE-I2, STORE-I5, STORE-I6). Signposts reconciliation's match step."""
        spatial = near is not None and radius is not None
        results = []
        for incident in self.all():
            if status is not None and incident.status != status:
                continue
            if incident_type is not None and incident.incident_type != incident_type:
                continue
            if spatial:
                dist = math.hypot(
                    incident.coords[0] - near[0], incident.coords[1] - near[1]
                )
                if dist > radius:
                    continue
            results.append(incident)
        if near is not None:
            results.sort(
                key=lambda i: math.hypot(i.coords[0] - near[0], i.coords[1] - near[1])
            )
        return results

    def update(
        self, incident_id: str, tick: int | None = None, **fields
    ) -> Incident:
        """Set the given belief fields on an incident (an unknown field name is
        an error), bump updated_tick when `tick` is given, log, return it
        (STORE-I3)."""
        incident = self._by_id[incident_id]
        for name, value in fields.items():
            if name in _PROTECTED_ON_UPDATE:
                raise ValueError(f"{name!r} is a protected field; use link()/close() instead")
            setattr(incident, name, value)
        if tick is not None:
            incident.updated_tick = tick
        self._log()
        return incident

    def link(
        self, incident_id: str, report_id: str, tick: int | None = None
    ) -> Incident:
        """Attach a supporting report_id (idempotent - no duplicates), bump
        updated_tick when `tick` is given, log, return it (STORE-I4)."""
        incident = self._by_id[incident_id]
        if report_id not in incident.report_ids:
            incident.report_ids.append(report_id)
        if tick is not None:
            incident.updated_tick = tick
        self._log()
        return incident

    def close(
        self, incident_id: str, reason: str, tick: int | None = None
    ) -> Incident:
        """Retire an incident: status closed, close_reason = reason, bump
        updated_tick when `tick` is given, log. A closed incident is excluded
        from find(status="open") (STORE-I5)."""
        incident = self._by_id[incident_id]
        incident.status = STATUS_CLOSED
        incident.close_reason = reason
        if tick is not None:
            incident.updated_tick = tick
        self._log()
        return incident
