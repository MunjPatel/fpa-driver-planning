"""Driver-based planning cube (Region x Product x Month) with Budget, Actual, and Forecast versions.

Mirrors how an EPM model (e.g. Anaplan) is structured: driver modules feed calculation modules, and versions
share the same logic so variances are explainable line by line.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import (ACTUALS_THROUGH_MONTH, BASE_UNITS, DEPARTMENTS, DISCOUNT, FISCAL_YEAR, HEADCOUNT_JAN, LIST_PRICE,
                    LOADED_COST_PER_HEAD, MARKETING_PROGRAM_PCT, MONTHLY_HIRES, MONTHLY_UNIT_GROWTH,
                    OTHER_OPEX_MONTHLY, PRODUCTS, REGIONS, SCENARIOS, SEED, UNIT_COST)

MONTHS = pd.period_range(f"{FISCAL_YEAR}-01", periods=12, freq="M")


def revenue_drivers(scenario: str = "Base") -> pd.DataFrame:
    s = SCENARIOS[scenario]
    rows = []
    for (region, product), u0 in BASE_UNITS.items():
        for k, m in enumerate(MONTHS):
            rows.append(dict(region=region, product=product, month=m,
                             units=u0 * (1 + MONTHLY_UNIT_GROWTH[region]) ** k * s["units"],
                             list_price=LIST_PRICE[product] * s["price"], discount=DISCOUNT[region],
                             unit_cost=UNIT_COST[product]))
    return pd.DataFrame(rows)


def headcount_drivers(scenario: str = "Base") -> pd.DataFrame:
    s = SCENARIOS[scenario]
    rows = []
    for dept in DEPARTMENTS:
        for k, m in enumerate(MONTHS):
            rows.append(dict(department=dept, month=m, headcount=HEADCOUNT_JAN[dept] + MONTHLY_HIRES[dept] * k * s["hires"],
                             cost_per_head=LOADED_COST_PER_HEAD[dept]))
    return pd.DataFrame(rows)


def calc_revenue(drv: pd.DataFrame) -> pd.DataFrame:
    out = drv.copy()
    out["net_price"] = out["list_price"] * (1 - out["discount"])
    out["revenue"] = out["units"] * out["net_price"]
    out["cogs"] = out["units"] * out["unit_cost"]
    out["gross_profit"] = out["revenue"] - out["cogs"]
    return out


def calc_opex(hc: pd.DataFrame, revenue_by_month: pd.Series) -> pd.DataFrame:
    out = hc.copy()
    out["people_cost"] = out["headcount"] * out["cost_per_head"]
    programs = (revenue_by_month * MARKETING_PROGRAM_PCT).rename("programs")
    out = out.merge(programs, left_on="month", right_index=True, how="left")
    out["programs"] = np.where(out["department"] == "Marketing", out["programs"], 0.0)
    out["other"] = np.where(out["department"] == "G&A", OTHER_OPEX_MONTHLY, 0.0)
    out["opex"] = out["people_cost"] + out["programs"] + out["other"]
    return out


def pnl(rev: pd.DataFrame, opex: pd.DataFrame) -> pd.DataFrame:
    r = rev.groupby("month")[["revenue", "cogs", "gross_profit"]].sum()
    o = opex.pivot_table(index="month", columns="department", values="opex", aggfunc="sum")
    o.columns = [f"opex_{c.lower().replace('&', '')}" for c in o.columns]
    p = r.join(o)
    p["total_opex"] = o.sum(axis=1)
    p["ebitda"] = p["gross_profit"] - p["total_opex"]
    p["gross_margin"] = p["gross_profit"] / p["revenue"]
    p["ebitda_margin"] = p["ebitda"] / p["revenue"]
    return p


def build_version(scenario: str = "Base") -> dict:
    rev = calc_revenue(revenue_drivers(scenario))
    opex = calc_opex(headcount_drivers(scenario), rev.groupby("month")["revenue"].sum())
    return dict(revenue=rev, opex=opex, pnl=pnl(rev, opex))


def simulate_actuals(budget: dict) -> dict:
    """Closed months deviate from budget in explainable ways (volume, price, mix, hiring lag)."""
    rng = np.random.default_rng(SEED)
    closed = MONTHS[:ACTUALS_THROUGH_MONTH]
    rev = budget["revenue"][budget["revenue"]["month"].isin(closed)].copy()
    vol_shock = {("EMEA", "Core"): 0.88, ("APAC", "Pro"): 1.18, ("North America", "Enterprise"): 1.10}
    for key, f in vol_shock.items():
        mask = (rev["region"] == key[0]) & (rev["product"] == key[1])
        rev.loc[mask, "units"] *= f
    rev["units"] *= rng.normal(1.0, 0.025, len(rev))
    rev.loc[rev["region"] == "EMEA", "discount"] += 0.03  # deeper EMEA discounting
    rev.loc[rev["product"] == "Pro", "list_price"] *= 1.04  # mid-year Pro price increase
    rev = calc_revenue(rev.drop(columns=["net_price", "revenue", "cogs", "gross_profit"]))

    hc = budget["opex"][budget["opex"]["month"].isin(closed)][["department", "month", "headcount", "cost_per_head"]].copy()
    hc.loc[hc["department"] == "R&D", "headcount"] -= np.linspace(0, 12, len(closed))  # hiring lag
    hc.loc[hc["department"] == "Sales", "cost_per_head"] *= 1.05  # commission overrun
    opex = calc_opex(hc, rev.groupby("month")["revenue"].sum())
    return dict(revenue=rev, opex=opex, pnl=pnl(rev, opex))


def reforecast(actuals: dict, budget: dict) -> dict:
    """Forecast = closed actuals + open months re-driven from the latest actual run-rate."""
    open_m = MONTHS[ACTUALS_THROUGH_MONTH:]
    last = MONTHS[ACTUALS_THROUGH_MONTH - 1]
    a_rev, b_rev = actuals["revenue"], budget["revenue"]
    a_last = a_rev[a_rev["month"] == last].set_index(["region", "product"])
    b_last = b_rev[b_rev["month"] == last].set_index(["region", "product"])
    fwd = b_rev[b_rev["month"].isin(open_m)].copy().set_index(["region", "product"])
    ratio = (a_last["units"] / b_last["units"]).reindex(fwd.index)
    fwd["units"] *= ratio
    fwd["list_price"] = a_last["list_price"].reindex(fwd.index).values
    fwd["discount"] = a_last["discount"].reindex(fwd.index).values
    fwd = calc_revenue(fwd.reset_index().drop(columns=["net_price", "revenue", "cogs", "gross_profit"]))
    rev = pd.concat([a_rev, fwd], ignore_index=True)

    a_hc = actuals["opex"][actuals["opex"]["month"] == last].set_index("department")
    b_hc = budget["opex"][budget["opex"]["month"].isin(open_m)][["department", "month", "headcount", "cost_per_head"]].copy()
    gap = (a_hc["headcount"] - budget["opex"][budget["opex"]["month"] == last].set_index("department")["headcount"])
    b_hc["headcount"] += b_hc["department"].map(gap)
    b_hc["cost_per_head"] = b_hc["department"].map(a_hc["cost_per_head"])
    hc = pd.concat([actuals["opex"][["department", "month", "headcount", "cost_per_head"]], b_hc], ignore_index=True)
    opex = calc_opex(hc, rev.groupby("month")["revenue"].sum())
    return dict(revenue=rev, opex=opex, pnl=pnl(rev, opex))


def month_list(through: int | None = None) -> list:
    return list(MONTHS[: through or len(MONTHS)])


__all__ = ["MONTHS", "REGIONS", "PRODUCTS", "build_version", "simulate_actuals", "reforecast", "month_list"]
