"""Offline regression fixtures distilled from 2026-12-30/31 HA history."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from types import ModuleType
import unittest

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "swedish_power"
pkg = ModuleType("swedish_power")
pkg.__path__ = [str(COMPONENT)]
sys.modules.setdefault("swedish_power", pkg)
from swedish_power.model import PowerReading, ProductionSnapshot  # noqa: E402
from swedish_power.quality import assess_production_quality  # noqa: E402

AT = datetime(2026, 12, 30, 18, 30, tzinfo=timezone.utc)
PARTS = {"hydro": 10000, "wind": 7500, "nuclear": 2500, "thermal": 100, "other": 223}


def snap(production=20323, consumption=22462, net_exchange=2139, *,
         at=AT, measured_at=AT):
    rows = dict(production=production, consumption=consumption,
                net_exchange=net_exchange, **PARTS)
    return ProductionSnapshot(
        readings={k: PowerReading(float(v), measured_at, "row", "valid")
                  for k, v in rows.items()},
        snapshot_at=measured_at, fetched_at=at,
    )


class QualityTests(unittest.TestCase):
    def test_baseline(self):
        self.assertTrue(all(not a.warnings for a in assess_production_quality(snap()).values()))

    def test_dec_30_consumption_946_and_exchange(self):
        before = snap(consumption=22462)
        after = snap(consumption=946, net_exchange=-21134, at=AT + timedelta(minutes=15))
        warnings = assess_production_quality(after, before)
        self.assertIn("rapid_change", warnings["consumption"].warnings)
        self.assertIn("extreme_exchange", warnings["net_exchange"].warnings)
        self.assertEqual(after.readings["consumption"].value_mw, 946)
        repeat = replace(after, fetched_at=AT + timedelta(minutes=30))
        self.assertIn("rapid_change", assess_production_quality(
            repeat, after, warnings
        )["consumption"].warnings)

    def test_dec_30_generation_11889(self):
        after = snap(production=11889, at=AT + timedelta(minutes=15))
        warnings = assess_production_quality(after, snap(production=20922))
        self.assertIn("rapid_change", warnings["production"].warnings)
        self.assertIn("generation_parts_mismatch", warnings["production"].warnings)

    def test_dec_31_consumption_15731_and_generation_18171(self):
        for metric, before, after in (("consumption", 21494, 15731),
                                      ("production", 19977, 18171)):
            old = snap(**{metric: before})
            new = snap(**{metric: after}, at=AT + timedelta(minutes=15))
            with self.subTest(metric=metric):
                self.assertIn("rapid_change",
                              assess_production_quality(new, old)[metric].warnings)

    def test_stale_is_not_suspect(self):
        old = snap()
        new = snap(consumption=946, at=AT + timedelta(minutes=15))
        readings = dict(new.readings)
        readings["consumption"] = replace(readings["consumption"], quality="stale")
        self.assertEqual(assess_production_quality(
            replace(new, readings=readings), old
        )["consumption"].warnings, ())

    def test_older_than_30_minutes_skips_jump_and_unaligned_categories(self):
        old = snap(production=20922)
        new = snap(production=11889, at=AT + timedelta(hours=2))
        readings = dict(new.readings)
        readings["hydro"] = replace(readings["hydro"],
                                     measured_at=AT - timedelta(hours=2))
        result = assess_production_quality(replace(new, readings=readings), old)
        self.assertNotIn("rapid_change", result["production"].warnings)
        self.assertNotIn("generation_parts_mismatch", result["production"].warnings)

    def test_balanced_exchange_does_not_prove_validity(self):
        old = snap(production=22080, consumption=22462, net_exchange=382)
        new = snap(production=22080, consumption=946, net_exchange=-21134,
                   at=AT + timedelta(minutes=15))
        self.assertEqual(946 - 22080 - (-21134), 0)
        self.assertIn("rapid_change",
                      assess_production_quality(new, old)["consumption"].warnings)


if __name__ == "__main__":
    unittest.main()
