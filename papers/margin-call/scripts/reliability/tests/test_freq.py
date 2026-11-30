import io
import pandas as pd
from freq import read_freq, daily_freq

CSV_2018 = "dtm,f\n2018-01-01 00:00:00 +0000,50.1\n2018-01-01 00:00:01 +0000,50.0\n"
CSV_2026 = "dtm,f\n2026-10-01,50.048\n2026-10-01 00:00:01,50.044\n"


def test_reads_both_timestamp_formats():
    a = read_freq(io.StringIO(CSV_2018)); b = read_freq(io.StringIO(CSV_2026))
    assert list(a.index) == [pd.Timestamp("2018-01-01 00:00:00"), pd.Timestamp("2018-01-01 00:00:01")]
    assert list(b.index) == [pd.Timestamp("2026-10-01 00:00:00"), pd.Timestamp("2026-10-01 00:00:01")]


def test_daily_measures():
    # 100 seconds on one day: 20 s below 49.8 (one run), 5 s above 50.2 (too short to count), 1 s below 49.5
    f = [50.0] * 60 + [49.7] * 19 + [49.4] + [50.0] * 15 + [50.25] * 5
    s = pd.Series(f, index=pd.date_range("2026-06-24", periods=100, freq="s"))
    d = daily_freq(s).iloc[0]
    assert d.seconds == 100
    assert d.pct_outside_49_8_50_2 == 25.0
    assert d.excursions_10s == 1          # only the 20-second low run lasts >= 10 s
    assert d.seconds_beyond_statutory == 1
    assert round(d.f_min, 2) == 49.4


def test_summer_offset_converted_to_utc():
    s = read_freq(io.StringIO("dtm,f\n2018-03-25 00:59:59 +0000,50.0\n2018-03-25 02:00:00 +0100,49.98\n"))
    assert list(s.index) == [pd.Timestamp("2018-03-25 00:59:59"), pd.Timestamp("2018-03-25 01:00:00")]


def test_low_and_high_counted_separately_and_bad_readings_dropped():
    # 60 s normal, a 3 s dip below 49.8, 12 s above 50.2, two spurious zeros (NESO files carry them)
    f = [50.0] * 60 + [49.7] * 3 + [50.0] * 5 + [50.3] * 12 + [0.0] * 2 + [50.0] * 18
    s = pd.Series(f, index=pd.date_range("2025-01-10", periods=100, freq="s"))
    d = daily_freq(s).iloc[0]
    assert d.seconds == 98 and d.bad_readings == 2
    assert d.seconds_below_49_8 == 3 and d.seconds_above_50_2 == 12
    assert d.dips_below_49_8 == 1 and d.dips_below_49_8_10s == 0
    assert d.spikes_above_50_2 == 1
    assert round(d.f_min, 2) == 49.7
