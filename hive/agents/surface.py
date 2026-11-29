"""Each adapter's classification of its framework's whole customization surface.

The rule (tasks/full-framework-surface.md): anything harness-shaped is a valve, and a lock
must name the principle that requires it. Each adapter keeps a `Surface` listing every native
option at the pinned version. Its tests compare the table with the installed framework, so a
version bump can't add an option nobody has classified.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

Status = Literal["expose", "lock", "irrelevant"]
STATUSES: tuple[Status, ...] = ("expose", "lock", "irrelevant")

# What a lock may cite: P3 (the model), P12 (spend), isolation (secrets, host, network beyond
# the gateway) or the experiment's run settings (timeouts, version, ceilings).
LOCK_REASON_PREFIXES = ("P3:", "P12:", "isolation:", "run:")


@dataclass(frozen=True)
class SurfaceEntry:
    name: str  # the framework's own name for the option, e.g. "compaction.reserveTokens"
    status: Status
    # expose: where a candidate sets it (may be ""); lock: "<principle>: why"; irrelevant: why.
    reason: str

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"{self.name}: status {self.status!r} is not one of {STATUSES}")
        if self.status != "expose" and not self.reason.strip():
            raise ValueError(f"{self.name}: a {self.status} entry needs a reason")
        if self.status == "lock" and not self.reason.startswith(LOCK_REASON_PREFIXES):
            raise ValueError(f"{self.name}: a lock must name its principle ({', '.join(LOCK_REASON_PREFIXES)})")


@dataclass(frozen=True)
class Surface:
    entries: tuple[SurfaceEntry, ...]

    def __post_init__(self) -> None:
        seen: set[str] = set()
        for entry in self.entries:
            if entry.name in seen:
                raise ValueError(f"{entry.name} is classified twice")
            seen.add(entry.name)

    def unclassified(self, native_names: Iterable[str]) -> list[str]:
        """The framework's options this table says nothing about, sorted."""
        known = {entry.name for entry in self.entries}
        return sorted(set(native_names) - known)

    def render_locks(self) -> str:
        """Markdown bullets for VALVES.md: what the overseer can't change, and why."""
        return "".join(f"- `{entry.name}`: {entry.reason}\n" for entry in self.entries if entry.status == "lock")
