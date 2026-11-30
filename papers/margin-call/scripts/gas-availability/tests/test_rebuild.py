import pandas as pd
from rebuild import event_segments

T = pd.Timestamp


def rev(n, pub, start, end, avail, kind="Planned", status="Inactive", normal=400, cause=""):
    return dict(revisionNumber=n, publishTime=T(pub), eventStartTime=T(start), eventEndTime=T(end),
                availableCapacity=avail, normalCapacity=normal, unavailabilityType=kind,
                eventStatus=status, cause=cause)


def test_revision_applies_from_its_publish_time_and_end_from_latest():
    # planned 10 days, published well ahead; extended mid-outage by 5 days
    revs = pd.DataFrame([
        rev(1, "2025-01-01", "2025-03-01", "2025-03-11", 0),
        rev(2, "2025-03-09", "2025-03-01", "2025-03-16", 0),
    ])
    segs = event_segments(revs, cap=400)
    planned = [s for s in segs if s[3] == "planned"]
    ext = [s for s in segs if s[3] == "extension"]
    assert planned == [(T("2025-03-01"), T("2025-03-11"), 400, "planned")]
    assert ext == [(T("2025-03-11"), T("2025-03-16"), 400, "extension")]


def test_dismissed_notice_in_force_until_dismissal():
    revs = pd.DataFrame([
        rev(1, "2025-05-01 10:00", "2025-05-01 09:00", "2025-05-03", 0, kind="Unplanned"),
        rev(2, "2025-05-02 00:00", "2025-05-01 09:00", "2025-05-03", 0, kind="Unplanned", status="Dismissed"),
    ])
    segs = event_segments(revs, cap=400)
    assert segs == [(T("2025-05-01 09:00"), T("2025-05-02 00:00"), 400, "unplanned")]


def test_unavailable_mw_uses_capped_normal_capacity():
    revs = pd.DataFrame([rev(1, "2025-05-01", "2025-05-01", "2025-05-02", 100, kind="Unplanned", normal=450)])
    assert event_segments(revs, cap=400)[0][2] == 300


def test_small_ambient_derate_excluded():
    revs = pd.DataFrame([rev(1, "2025-07-01", "2025-07-01", "2025-07-02", 300, kind="Unplanned",
                             cause="High ambient temperature")])
    assert event_segments(revs, cap=400) == []


def test_unplanned_type_citing_planned_outage_is_planned():
    revs = pd.DataFrame([rev(1, "2025-05-01", "2025-05-01", "2025-05-02", 0, kind="Unplanned",
                             cause="Extension of planned outage")])
    assert event_segments(revs, cap=400)[0][3] == "planned"


def test_short_notice_planned_continuing_advance_plan_is_extension():
    from rebuild import unit_segments
    df = pd.DataFrame([
        dict(mrid="A", **rev(1, "2025-01-01", "2025-03-01", "2025-03-11", 0)),
        dict(mrid="B", **rev(1, "2025-03-10 12:00", "2025-03-11", "2025-03-14", 0)),
    ])
    kinds = [(s[0], s[3]) for s in unit_segments(df, cap=400)]
    assert (T("2025-03-11"), "extension") in kinds


def test_short_notice_planned_continuing_unplanned_is_unplanned():
    from rebuild import unit_segments
    df = pd.DataFrame([
        dict(mrid="A", **rev(1, "2025-03-01 02:00", "2025-03-01", "2025-03-05", 0, kind="Unplanned")),
        dict(mrid="B", **rev(1, "2025-03-04 12:00", "2025-03-05", "2025-03-09", 0)),
    ])
    kinds = [(s[0], s[3]) for s in unit_segments(df, cap=400)]
    assert (T("2025-03-05"), "unplanned") in kinds


def test_revisions_published_after_cutoff_ignored():
    from rebuild import unit_segments
    df = pd.DataFrame([
        dict(mrid="A", **rev(1, "2026-10-01", "2026-10-01", "2026-10-10", 0, kind="Unplanned")),
        dict(mrid="A", **rev(2, "2026-11-05", "2026-10-01", "2026-12-31", 0, kind="Unplanned")),
    ])
    segs = unit_segments(df, cap=400, cutoff=T("2026-10-28 23:59"))
    assert segs[-1][1] == T("2026-10-10")
