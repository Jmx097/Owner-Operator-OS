"""Small immutable-ish models used by the local Founder Cockpit snapshot."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class SourceFreshness:
    source: str
    state: str
    asOf: str | None
    ageHours: float | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FounderAction:
    id: str
    title: str
    state: str
    summary: str
    asOf: str
    sourceFreshness: SourceFreshness
    strategic_fit: int = 0
    quality: int = 0
    cost: int = 0
    speed: int = 0

    def to_dict(self, rank: int) -> dict[str, Any]:
        return {
            "rank": rank,
            "id": self.id,
            "title": self.title,
            "state": self.state,
            "summary": self.summary,
            "asOf": self.asOf,
            "sourceFreshness": self.sourceFreshness.to_dict(),
        }
