import pandas as pd
from units import pn_mean, ran, classify

T = pd.Timestamp


def seg(a, b, lf, lt):
    return dict(timeFrom=a, timeTo=b, levelFrom=lf, levelTo=lt)


def test_pn_mean_integrates_ramps_over_the_window():
    rows = pd.DataFrame([seg("2026-06-24T18:00:00Z", "2026-06-24T18:30:00Z", 0, 400),
                         seg("2026-06-24T18:30:00Z", "2026-06-24T19:00:00Z", 400, 400),
                         seg("2026-06-24T19:00:00Z", "2026-06-24T19:30:00Z", 999, 999)])
    assert pn_mean(rows, T("2026-06-24 18:00"), T("2026-06-24 19:00")) == 300


def test_ran_looks_for_any_output_in_the_period():
    rows = pd.DataFrame([seg("2026-06-20T07:00:00Z", "2026-06-20T07:30:00Z", 0, 150),
                         seg("2026-06-24T18:00:00Z", "2026-06-24T19:00:00Z", 0, 0)])
    assert ran(rows, T("2026-06-18"), T("2026-06-24 18:00"))
    assert not ran(rows, T("2026-06-21"), T("2026-06-24 18:00"))


def test_classify_units():
    assert classify(avail_mw=100, cap=400, running_mw=0, ran_before=True) == "out"
    assert classify(avail_mw=400, cap=400, running_mw=250, ran_before=True) == "running"
    assert classify(avail_mw=400, cap=400, running_mw=0, ran_before=True) == "idle, ran in previous 6 days"
    assert classify(avail_mw=400, cap=400, running_mw=0, ran_before=False) == "idle, no run in previous 6 days"
