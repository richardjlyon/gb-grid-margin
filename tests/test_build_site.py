"""Build-writer tests — network-free (fetchers monkeypatched). Pin the provenance
block, the verdict==engine invariant, and the fail-safe fallback protection.
"""

import json
from datetime import datetime

import pytest

from engine import build_site, grid_engine
from engine.models import EmbeddedRow, FuelInstRecord

SNAP = "2026-06-25T13:30:00Z"
MIX = {"CCGT": 6000, "WIND": 5000, "NUCLEAR": 3000, "BIOMASS": 2000,
       "INTFR": 1500, "OTHER": 500}
EMBEDDED = {"solar_mw": 8000, "wind_mw": 1000, "solar_capacity_mw": 22000,
            "wind_capacity_mw": 6400, "time": "2026-06-25T13:30Z"}
EMBEDDED_ROWS = [EmbeddedRow.model_validate({
    "DATE_GMT": "2026-06-25T00:00:00", "TIME_GMT": "13:30",
    "EMBEDDED_SOLAR_FORECAST": 8000, "EMBEDDED_WIND_FORECAST": 1000,
    "EMBEDDED_SOLAR_CAPACITY": 22000, "EMBEDDED_WIND_CAPACITY": 6400,
})]
PVLIVE = {"solar_mw": 8200, "time": SNAP}   # within 10% of embedded solar
INDO = 18000                                 # indo + embedded(9000) == demand(27000)
INDO_START = "2026-06-25T13:15:00Z"          # midpoint 13:30 == SNAP → aligned recon


@pytest.fixture
def patched(monkeypatch):
    records = [FuelInstRecord.model_validate(
        {"startTime": SNAP, "fuelType": k, "generation": v}) for k, v in MIX.items()]
    monkeypatch.setattr(grid_engine, "fetch_fuelinst", lambda: records)
    monkeypatch.setattr(grid_engine, "fetch_embedded_rows", lambda: list(EMBEDDED_ROWS))
    monkeypatch.setattr(grid_engine, "fetch_pvlive_solar", lambda: dict(PVLIVE))
    monkeypatch.setattr(grid_engine, "fetch_indo", lambda: (INDO, INDO_START))


@pytest.fixture
def clock(monkeypatch):
    """Sleeping moves this clock instead of waiting; .now is seconds since the build began."""
    class Clock:
        now = 0.0

        def monotonic(self):
            return self.now

        def sleep(self, s):
            self.now += s
    c = Clock()
    monkeypatch.setattr(build_site, "time", c)
    return c


def test_build_writes_payload_with_full_provenance(patched, tmp_path):
    target = tmp_path / "latest.json"
    assert build_site.build(target) == 0
    data = json.loads(target.read_text())
    assert data["schema_version"] == 1
    p = data["provenance"]
    datetime.fromisoformat(p["build_time_utc"])            # parses as ISO datetime
    assert isinstance(p["embedded_age_min"], (int, float))
    assert p["solar_capacity_mw"] == 22000                 # live trap denominators present
    assert p["wind_capacity_mw"] == 6400
    assert p["indo"] == INDO


def test_build_verdict_equals_engine(patched, tmp_path):
    target = tmp_path / "latest.json"
    build_site.build(target)
    v = json.loads(target.read_text())["verdict"]
    expected = grid_engine.compute_verdict(MIX, EMBEDDED)
    for k in expected:
        if k == "snapshot":
            continue
        assert v[k] == expected[k]                          # build adds no math


def test_failed_build_leaves_fallback_byte_identical(patched, monkeypatch, tmp_path):
    target = tmp_path / "latest.json"
    seed = '{"seed":"known-good"}\n'
    target.write_text(seed)
    # Force the cross-check guard to trip: PV_Live far from the NESO solar figure.
    monkeypatch.setattr(grid_engine, "fetch_pvlive_solar", lambda: {"solar_mw": 1000, "time": SNAP})
    assert build_site.build(target) == 1
    assert target.read_text() == seed                       # os.replace never ran


def test_failed_build_leaves_no_temp_file(patched, clock, monkeypatch, tmp_path):
    target = tmp_path / "latest.json"
    monkeypatch.setattr(grid_engine, "fetch_indo",
                        lambda: (_ for _ in ()).throw(RuntimeError("feed down")))
    assert build_site.build(target) == 1
    assert list(tmp_path.glob(".latest-*.tmp")) == []


# --- waiting out a feed gap --------------------------------------------------
#
# 12 Dec 2026: NESO timed out twice at 11:32Z and answered with no records at 15:47Z, and
# each time the build gave up within seconds. Two such runs in a row darkened the site.

@pytest.mark.parametrize("feed", ["fetch_fuelinst", "fetch_embedded_rows",
                                  "fetch_pvlive_solar", "fetch_indo"])
def test_build_waits_out_a_feed_that_is_down_for_three_minutes(patched, clock, monkeypatch, tmp_path, feed):
    good = getattr(grid_engine, feed)

    def down_then_up():
        if clock.now < 180:
            raise TimeoutError("The read operation timed out")
        return good()
    monkeypatch.setattr(grid_engine, feed, down_then_up)
    target = tmp_path / "latest.json"
    assert build_site.build(target) == 0
    assert json.loads(target.read_text())["verdict"]["snapshot"] == SNAP


def test_build_waits_out_an_empty_fuelinst_reply(patched, clock, monkeypatch, tmp_path):
    """3 Dec 2026 14:14Z: Elexon answered 200 with no records."""
    good = grid_engine.fetch_fuelinst
    monkeypatch.setattr(grid_engine, "fetch_fuelinst", lambda: good() if clock.now >= 180 else [])
    assert build_site.build(tmp_path / "latest.json") == 0


def test_build_gives_up_on_a_feed_that_stays_down(patched, clock, monkeypatch, tmp_path):
    """An outage must still fail the run, loudly and in bounded time, with the good file kept."""
    target = tmp_path / "latest.json"
    target.write_text("SENTINEL")

    def down():
        raise TimeoutError("The read operation timed out")
    monkeypatch.setattr(grid_engine, "fetch_embedded_rows", down)
    assert build_site.build(target) == 1
    assert target.read_text() == "SENTINEL"
    assert 180 < clock.now <= 600
