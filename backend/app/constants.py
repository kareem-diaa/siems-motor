"""Locked constants (CLAUDE.md §3). Do not change; import them, never retype them."""

# Locked for all program weeks (team decision 27 Nov 2026)
TARIFF_EGP_PER_KWH = 2.55  # EGP/kWh (EgyptERA / Arab Finance, 14 May 2026)
EGP_PER_USD = 53.0  # CBE rate, confirmed 27 Nov 2026
EF_KGCO2_PER_KWH = 0.411  # IFI harmonized grid factor, Egypt (411 g/kWh)

# Week 1 baseline (Projected): 55 kW compressor, 70 % load factor, 6,000 h/yr
BASELINE_KWH_YR = 231_000
BASELINE_EGP_YR = 589_050  # 231,000 × 2.55
BASELINE_TCO2_YR = 94.9  # 231 MWh × 0.411

# Week 3 financial model (Projected), 6 Dec 2026: one pilot = 3 motors, N = 5 yr, excl. VAT
CAPEX_USD = 506  # EGP 26,799
OPEX_USD_YR = 206
SAVINGS_SCENARIOS = {  # Targeted % → Projected values
    "low": {"pct": 0.05, "usd_yr": 556},
    "base": {"pct": 0.10, "usd_yr": 1_111, "kwh_yr": 23_100, "tco2_yr": 9.49},
    "high": {"pct": 0.20, "usd_yr": 2_223},
}
PAYBACK_YR = {"base": 0.56, "low": 1.45, "base_cost+20%": 0.70, "low_cost+20%": 1.97}
NPV_USD = {"base": 2_925, "low": 819, "base_cost+20%": 2_668, "low_cost+20%": 561}
ROI_PCT = {"base": 795, "base_cost+20%": 612}
PRICING_PROPOSED = {  # proposed, not agreed
    "setup_egp_per_motor": 15_000,
    "monthly_egp_per_motor": 500,
}


def kwh_to_egp(kwh: float) -> float:
    """Energy cost in EGP at the locked tariff."""
    return kwh * TARIFF_EGP_PER_KWH


def egp_to_usd(egp: float) -> float:
    """EGP to USD at the locked rate."""
    return egp / EGP_PER_USD


def kwh_to_kgco2(kwh: float) -> float:
    """Grid emissions in kgCO₂ at the locked Egypt factor."""
    return kwh * EF_KGCO2_PER_KWH
