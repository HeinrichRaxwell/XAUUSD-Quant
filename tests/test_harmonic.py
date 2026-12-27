import numpy as np
import pandas as pd
import pytest

from xauusd_quant.harmonic_quant_engine import HARMONIC_SPECS, calculate_prz, draw_monte_carlo_projection, find_harmonic_pattern, leg_ratios


def chart(points, seg=8, tail=4):
    xs = np.concatenate([np.linspace(a, b, seg, endpoint=False) for a, b in zip(points[:-1], points[1:])] + [np.linspace(points[-1], points[-1] + (points[-2] - points[-1]) * .1, tail + 1)])
    xs = np.r_[points[0] + (points[1] - points[0]) * np.linspace(.3, .05, 4), xs]
    return pd.DataFrame({"Open": xs, "High": xs, "Low": xs, "Close": xs}, index=pd.date_range("2026-01-01", periods=len(xs), freq="h"))


def bull(ab, bc, ad=None, cd_xc=None, xa=100.0, x=4000.0):
    a = x + xa; b = a - ab * xa; c = b + bc * ab * xa
    return [x, a, b, c, a - ad * xa if ad else c - cd_xc * (c - x)]


@pytest.mark.parametrize("nama,p", [("Gartley", bull(.618, .5, .786)), ("Bat", bull(.45, .6, .886)), ("Butterfly", bull(.786, .6, 1.3)),
                                    ("Crab", bull(.618, .8, 1.618)), ("Deep Crab", bull(.886, .6, 1.618)), ("Cypher", bull(.5, 1.7, cd_xc=.786)), ("Shark", bull(.5, 1.3, cd_xc=1.0))])
def test_pola_buku_dikenali(nama, p):
    r = find_harmonic_pattern(chart(p), tolerance=0.03)
    assert r and r["pattern_name"] == nama and r["direction"] == "BUY"
    z = calculate_prz(r, chart(p))
    assert z["zone_bottom"] - 0.02 <= p[-1] <= z["zone_top"] + 0.02 and z["sl"] < z["entry"] < z["tp"]


def test_tidak_mengarang_pola():
    assert find_harmonic_pattern(chart([4000, 4100, 4090, 4099, 4095]), 0.03) is None
    assert find_harmonic_pattern(chart([4000, 4100])) is None


def test_pola_lama_tidak_ditampilkan():
    assert find_harmonic_pattern(chart(bull(.618, .5, .786), tail=40), 0.03) is None


def test_geometri_konsisten():
    r = leg_ratios(*bull(.618, .5, .786))
    assert r["ad_xa"] == pytest.approx(r["ab_xa"] * (1 + r["bc_ab"] * (r["cd_bc"] - 1)))
    assert set(HARMONIC_SPECS) == {"Gartley", "Bat", "Alt Bat", "Butterfly", "Crab", "Deep Crab", "Cypher", "Shark"}


def test_proyeksi_sampai_ujung_dan_tahan_akhir_pekan(ohlc):
    d = ohlc.tail(300)
    p = draw_monte_carlo_projection(d, 25)
    assert (p[-1]["time"] - p[0]["time"]) == 25 * 3600
    lompat = d.copy(); lompat.index = d.index[:-1].append(pd.DatetimeIndex([d.index[-1] + pd.Timedelta(hours=49)]))
    q = draw_monte_carlo_projection(lompat, 25)
    assert (q[-1]["time"] - q[0]["time"]) == 25 * 3600
