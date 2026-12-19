"""Budget-vs-actual variance analysis with an exact price / volume / mix revenue bridge."""
from __future__ import annotations

import pandas as pd


def revenue_bridge(budget_rev: pd.DataFrame, actual_rev: pd.DataFrame, months: list) -> pd.DataFrame:
    """Decompose revenue variance by region x product into volume, mix, and price effects (sums exactly)."""
    key = ["region", "product"]
    b = budget_rev[budget_rev["month"].isin(months)].groupby(key)[["units", "revenue"]].sum()
    a = actual_rev[actual_rev["month"].isin(months)].groupby(key)[["units", "revenue"]].sum()
    b["price"], a["price"] = b["revenue"] / b["units"], a["revenue"] / a["units"]
    tot_b, tot_a = b["units"].sum(), a["units"].sum()
    b_mix, a_mix = b["units"] / tot_b, a["units"] / tot_a
    out = pd.DataFrame(index=b.index)
    out["budget_revenue"] = b["revenue"]
    out["actual_revenue"] = a["revenue"]
    out["volume_effect"] = (tot_a - tot_b) * b_mix * b["price"]
    out["mix_effect"] = tot_a * (a_mix - b_mix) * b["price"]
    out["price_effect"] = a["units"] * (a["price"] - b["price"])
    out["total_variance"] = out["actual_revenue"] - out["budget_revenue"]
    out["check"] = out["volume_effect"] + out["mix_effect"] + out["price_effect"] - out["total_variance"]
    return out


def pnl_variance(budget_pnl: pd.DataFrame, actual_pnl: pd.DataFrame, months: list) -> pd.DataFrame:
    b = budget_pnl.loc[months].sum(numeric_only=True)
    a = actual_pnl.loc[months].sum(numeric_only=True)
    lines = [c for c in b.index if not c.endswith("margin")]
    df = pd.DataFrame({"budget": b[lines], "actual": a[lines]})
    df["variance"] = df["actual"] - df["budget"]
    df["variance_pct"] = df["variance"] / df["budget"].abs()
    cost_lines = [c for c in lines if c.startswith("opex") or c in ("cogs", "total_opex")]
    df["favorable"] = [(v <= 0) if ln in cost_lines else (v >= 0) for ln, v in zip(df.index, df["variance"])]
    return df


def opex_drivers(budget_opex: pd.DataFrame, actual_opex: pd.DataFrame, months: list) -> pd.DataFrame:
    """Split people-cost variance into headcount (rate held at budget) and cost-per-head effects."""
    def agg(df):
        d = df[df["month"].isin(months)].groupby("department")
        return pd.DataFrame({"hc_months": d["headcount"].sum(), "people_cost": d["people_cost"].sum(),
                             "programs": d["programs"].sum(), "other": d["other"].sum()})
    b, a = agg(budget_opex), agg(actual_opex)
    b_rate, a_rate = b["people_cost"] / b["hc_months"], a["people_cost"] / a["hc_months"]
    out = pd.DataFrame(index=b.index)
    out["headcount_effect"] = (a["hc_months"] - b["hc_months"]) * b_rate
    out["rate_effect"] = a["hc_months"] * (a_rate - b_rate)
    out["programs_effect"] = a["programs"] - b["programs"]
    out["total_people_and_programs"] = out.sum(axis=1)
    out["people_cost_variance"] = a["people_cost"] - b["people_cost"]
    out["avg_headcount_budget"] = b["hc_months"] / len(months)
    out["avg_headcount_actual"] = a["hc_months"] / len(months)
    return out
