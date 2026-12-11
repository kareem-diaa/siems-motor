"""Derived values must follow from the locked constants (CLAUDE.md §3)."""

from math import isclose

from backend.app import constants as c


def test_sanity_chain_from_claude_md():
    egp = c.kwh_to_egp(23_100)
    assert isclose(egp, 58_905)
    assert round(c.egp_to_usd(egp)) == 1_111
    assert round(c.kwh_to_kgco2(23_100)) == 9_494


def test_week1_baseline_matches_the_constants():
    assert isclose(c.kwh_to_egp(c.BASELINE_KWH_YR), c.BASELINE_EGP_YR)
    assert round(c.kwh_to_kgco2(c.BASELINE_KWH_YR) / 1000, 1) == c.BASELINE_TCO2_YR


def test_savings_scenarios_match_the_baseline():
    for scenario in c.SAVINGS_SCENARIOS.values():
        usd = c.egp_to_usd(c.kwh_to_egp(c.BASELINE_KWH_YR * scenario["pct"]))
        assert round(usd) == scenario["usd_yr"]
    base = c.SAVINGS_SCENARIOS["base"]
    assert isclose(c.BASELINE_KWH_YR * base["pct"], base["kwh_yr"])
    assert round(c.kwh_to_kgco2(base["kwh_yr"]) / 1000, 2) == base["tco2_yr"]
