"""Interconnector availability from Elexon REMIT outage notices (aios-harness#319).

Fixtures are real Elexon REMIT messages for IFA (I_IEG-FRAN1), saved 6 Dec 2026:
- ifa_construction_rev3: planned works 24 Oct - 12 Dec 2026, headline availableCapacity 1500 MW,
  but an outageProfile of 1000 MW until 1 Dec 16:53, 1500 MW to 11 Dec 08:00, then 1000 MW.
- ifa_cooling_rev4: unplanned trip 17 Nov 23:16 - 18 Nov 01:09, 0 MW available (it says the
  construction notice is already taken into account).
"""
import json
from pathlib import Path

from engine import remit

FIX = Path(__file__).parent / "fixtures" / "remit"


def _msg(name):
    return json.loads((FIX / f"{name}.json").read_text())["data"][0]


def _avail(*names):
    return remit.Availability([remit.parse_notice(_msg(n)) for n in names])


def test_profile_overrides_headline_capacity():
    a = _avail("ifa_construction_rev3")
    # Mid-November: the profile says 1000 MW, not the headline 1500.
    assert a.leg_mw("INTFR", "2026-11-15T12:00:00Z", rated=2000) == 1000
    # After 1 Dec 16:53 the profile steps up to 1500.
    assert a.leg_mw("INTFR", "2026-12-05T12:00:00Z", rated=2000) == 1500


def test_no_notice_means_full_rated_capacity():
    a = _avail("ifa_construction_rev3")
    assert a.leg_mw("INTFR", "2026-10-01T12:00:00Z", rated=2000) == 2000   # before the works
    assert a.leg_mw("INTNED", "2026-11-15T12:00:00Z", rated=1000) == 1000  # another cable


def test_overlapping_notices_take_the_lowest():
    # The cooling trip already counts the works (its own text says so): 0 MW during the trip.
    a = _avail("ifa_construction_rev3", "ifa_cooling_rev4")
    assert a.leg_mw("INTFR", "2026-11-18T00:00:00Z", rated=2000) == 0
    assert a.leg_mw("INTFR", "2026-11-18T02:00:00Z", rated=2000) == 1000   # trip over


def _raw(**over):
    m = _msg("ifa_cooling_rev4")
    m.update(over)
    return m


def test_dismissed_notice_is_ignored():
    a = remit.Availability([remit.parse_notice(_raw(eventStatus="Dismissed"))])
    assert a.leg_mw("INTFR", "2026-11-18T00:00:00Z", rated=2000) == 2000


def test_only_the_latest_revision_of_a_notice_counts():
    old = remit.parse_notice(_raw(revisionNumber=1, availableCapacity=500.0))
    new = remit.parse_notice(_raw(revisionNumber=4, availableCapacity=1200.0))
    for order in ([old, new], [new, old]):
        a = remit.Availability(order)
        assert a.leg_mw("INTFR", "2026-11-18T00:00:00Z", rated=2000) == 1200


def test_declared_capacity_never_exceeds_rated():
    # Viking Link notices say normal 1456 MW; the site's rated figure (DESNZ) is 1400.
    a = remit.Availability([remit.parse_notice(_raw(availableCapacity=1900.0))])
    assert a.leg_mw("INTFR", "2026-11-18T00:00:00Z", rated=1400) == 1400


def test_odd_values_are_skipped_not_trusted():
    # Moyle notices carry normalCapacity 0.0 with availableCapacity 250: the available figure is
    # still a real declaration. A missing or negative available figure is not, and is ignored.
    moyle = remit.parse_notice(_raw(assetId="I_IEG-MOYL1", normalCapacity=0.0, availableCapacity=250.0))
    blank = remit.parse_notice(_raw(availableCapacity=None))
    neg = remit.parse_notice(_raw(availableCapacity=-5.0))
    a = remit.Availability([moyle, blank, neg])
    assert a.leg_mw("INTIRL", "2026-11-18T00:00:00Z", rated=500) == 250
    assert a.leg_mw("INTFR", "2026-11-18T00:00:00Z", rated=2000) == 2000


def test_unknown_asset_is_rejected_loudly():
    import pytest
    with pytest.raises(ValueError):
        remit.parse_notice(_raw(assetId="I_IEG-NEW99"))


# ── the store: notices + the window they cover ─────────────────────────────────

def test_merge_keeps_latest_revision_and_extends_coverage():
    s = remit.empty_store()
    s = remit.merge(s, [remit.parse_notice(_raw(revisionNumber=1))], "2026-11-10", "2026-11-17")
    s = remit.merge(s, [remit.parse_notice(_raw(revisionNumber=4))], "2026-11-17", "2026-11-24")
    assert [n["revision"] for n in s["notices"]] == [4]
    assert s["coverage"] == {"from": "2026-11-10", "to": "2026-11-24"}


def test_merge_refuses_a_gap_in_coverage():
    import pytest
    s = remit.merge(remit.empty_store(), [], "2026-11-10", "2026-11-17")
    with pytest.raises(ValueError):
        remit.merge(s, [], "2026-11-20", "2026-11-27")   # 17-20 Nov never fetched


def test_guard_store_needs_coverage_of_the_whole_span():
    import pytest
    from engine.guards import GuardError
    s = remit.merge(remit.empty_store(), [], "2025-12-01", "2026-12-06")
    remit.guard_store(s, "2025-12-02", "2026-12-01")
    with pytest.raises(GuardError):
        remit.guard_store(s, "2025-11-30", "2026-12-01")   # carpet starts before the store
    with pytest.raises(GuardError):
        remit.guard_store(s, "2025-12-02", "2026-12-07")   # settled data runs past the store


def test_guard_store_rejects_a_notice_for_an_unknown_cable():
    import pytest
    from engine.guards import GuardError
    n = remit.parse_notice(_raw())
    n["leg"] = "INTXX"
    s = remit.merge(remit.empty_store(), [n], "2026-11-10", "2026-11-17")
    with pytest.raises(GuardError):
        remit.guard_store(s, "2026-11-10", "2026-11-17")


# ── fetching from Elexon (the web replaced by a dict of canned replies) ─────────────

def test_fetch_window_asks_each_cable_in_seven_day_chunks_and_reads_details():
    asked = []
    details = {933367: _msg("ifa_cooling_rev4"), 936781: _msg("ifa_construction_rev3")}

    def get_json(url):
        asked.append(url)
        if "/remit/list/by-event" in url:
            if "assetId=I_IEG-FRAN1" in url and "from=2026-11-15" in url:
                return {"data": [{"id": 933367}, {"id": 936781}]}
            return {"data": []}
        ids = [int(p.split("=")[1]) for p in url.split("?")[1].split("&") if p.startswith("messageId=")]
        return {"data": [details[i] for i in ids]}

    notices = remit.fetch_window("2026-11-08", "2026-11-20", get_json=get_json)
    lists = [u for u in asked if "/list/by-event" in u]
    assert len(lists) == 10 * 2                      # ten cables x two chunks (8-15, 15-20 Nov)
    assert all("latestRevisionOnly=true" in u for u in lists)
    assert sorted(n["mrid"] for n in notices) == sorted(m["mrid"] for m in details.values())
