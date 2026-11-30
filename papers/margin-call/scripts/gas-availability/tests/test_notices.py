import pandas as pd
from notices import notice_windows

T = pd.Timestamp

# Trimmed from NESO's Electricity Margin Notice issued 22:05 on 23 June 2026 (Elexon /system/warnings).
EMN_23_JUNE = ("From : Power System Manager – NESO Electricity Control Centre\r\\n\r\\nELECTRICITY MARGIN NOTICE \r\\n\r\\n"
               "For the period:\r\\nfrom 19:00 hrs to 22:00 hrs on Wednesday   24/06/2026  \r\\n             \r\\n"
               "There is a reduced system margin. System margin shortfall 1900 MW\r\\n\r\\n"
               "1300 MW of generation is excluded from the available system margin due to system constraints.\r\\n")
CANCEL = ("NOTIFICATION CANCELLATION of GB TRANSMISSION SYSTEM WARNING \r\\n ELECTRICITY MARGIN NOTICE \r\\n "
          "issued for the period from 19:00 hrs to 22:00 hrs on \r\\nWednesday 24/06/2026")


def test_margin_notice_gives_uk_window_in_utc_and_shortfall():
    rows = [{"publishTime": "2026-06-23T21:04:00Z", "warningType": "ELECTRICITY MARGIN NOTICE", "warningText": EMN_23_JUNE}]
    n = notice_windows(rows)
    assert len(n) == 1
    r = n.iloc[0]
    # 19:00-22:00 BST on 24 June = 18:00-21:00 UTC
    assert r.start == T("2026-06-24 18:00") and r.end == T("2026-06-24 21:00")
    assert r.shortfall_mw == 1900 and r.excluded_mw == 1300


def test_cancellations_and_other_warnings_ignored():
    rows = [{"publishTime": "2026-06-24T12:20:00Z", "warningType": "ELECTRICITY MARGIN NOTICE", "warningText": CANCEL},
            {"publishTime": "2026-06-24T12:20:00Z", "warningType": "SO-SO TRADES", "warningText": "prices"}]
    assert len(notice_windows(rows)) == 0
