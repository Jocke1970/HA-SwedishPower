"""Non-destructive warnings for fresh but suspicious Statnett values.

Warnings are heuristic, not evidence that upstream data is wrong.
Keep raw power and the 90-minute freshness gate unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Mapping

from .model import ProductionSnapshot

PARTS = ("hydro", "wind", "nuclear", "thermal", "other")


@dataclass(frozen=True)
class QualityAssessment:
    warnings: tuple[str, ...] = ()
    change_mw: float | None = None
    change_pct: float | None = None
    parts_delta_mw: float | None = None


def assess_production_quality(
    current: ProductionSnapshot,
    previous: ProductionSnapshot | None = None,
    previous_assessments: Mapping[str, QualityAssessment] | None = None,
) -> dict[str, QualityAssessment]:
    """Non-blocking warning-only assessment, never modify a source reading."""
    previous_assessments = previous_assessments or {}
    recent = (
        previous is not None
        and timedelta(0) < current.fetched_at - previous.fetched_at
        <= timedelta(minutes=30)
    )
    assessments: dict[str, QualityAssessment] = {}
    for key, reading in current.readings.items():
        flags: list[str] = []
        delta = percent = parts_delta = None
        if reading.quality == "valid" and reading.value_mw is not None:
            if key in ("production", "consumption") and recent and previous:
                old = previous.readings.get(key)
                if old and old.quality == "valid" and old.value_mw is not None:
                    delta = round(reading.value_mw - old.value_mw, 3)
                    percent = round(100 * delta / max(abs(old.value_mw), 1), 2)
                    if abs(delta) >= 1500 and abs(percent) >= 8:
                        flags.append("rapid_change")
                    elif delta == 0 and "rapid_change" in previous_assessments.get(
                        key, QualityAssessment()
                    ).warnings:
                        flags.append("rapid_change")
            if key == "net_exchange" and abs(reading.value_mw) >= 12000:
                flags.append("extreme_exchange")
            if key == "production":
                rows = [reading, *(current.readings.get(p) for p in PARTS)]
                if all(
                    r is not None and r.quality == "valid"
                    and r.value_mw is not None and r.measured_at is not None
                    for r in rows
                ):
                    times = [r.measured_at for r in rows]
                    if max(times) - min(times) <= timedelta(minutes=15):
                        parts_delta = round(
                            sum(r.value_mw for r in rows[1:]) - reading.value_mw, 3
                        )
                        if (
                            abs(parts_delta) >= 500
                            and abs(parts_delta) / max(abs(reading.value_mw), 1) >= 0.03
                        ):
                            flags.append("generation_parts_mismatch")
        assessments[key] = QualityAssessment(tuple(flags), delta, percent, parts_delta)
    return assessments
