"""Streamlit dashboard: driver-based FP&A planning, variance analysis, and verified AI commentary."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "shared"))
from commentary import build_facts, corrupt, template_draft, verify  # noqa: E402
from config import ACTUALS_THROUGH_MONTH, SCENARIOS  # noqa: E402
from planning import build_version, month_list, reforecast, simulate_actuals  # noqa: E402
from plot_theme import COLORS, apply_plotly_theme  # noqa: E402
from variance import opex_drivers, pnl_variance, revenue_bridge  # noqa: E402

st.set_page_config(page_title="FP&A Driver Planning", page_icon="📊", layout="wide")
st.markdown(f"<style>.stApp {{background-color:{COLORS['bg']}; color:{COLORS['text']};}}</style>",
            unsafe_allow_html=True)


@st.cache_data
def run():
    budget = build_version("Base")
    actuals = simulate_actuals(budget)
    fcst = reforecast(actuals, budget)
    ytd = month_list(ACTUALS_THROUGH_MONTH)
    var = pnl_variance(budget["pnl"], actuals["pnl"], ytd)
    bridge = revenue_bridge(budget["revenue"], actuals["revenue"], ytd)
    opex = opex_drivers(budget["opex"], actuals["opex"], ytd)
    scen = {s: build_version(s)["pnl"] for s in SCENARIOS}
    facts = build_facts(var, bridge, opex, fcst["pnl"], budget["pnl"])
    return budget, actuals, fcst, var, bridge, opex, scen, facts


budget, actuals, fcst, var, bridge, opex, scen, facts = run()
M = lambda v: f"${v / 1e6:,.1f}M"  # noqa: E731

st.title("FP&A Driver Planning: Budget, Reforecast & Verified Commentary")
st.caption(f"Region × product revenue drivers and department headcount drivers. Actuals closed through month "
           f"{ACTUALS_THROUGH_MONTH}; remaining months reforecast from the latest run-rate.")
c = st.columns(4)
c[0].metric("YTD revenue", M(var.at["revenue", "actual"]), f"{var.at['revenue', 'variance_pct']:+.1%} vs budget")
c[1].metric("YTD EBITDA", M(var.at["ebitda", "actual"]), f"{var.at['ebitda', 'variance_pct']:+.1%} vs budget")
c[2].metric("FY revenue forecast", M(fcst["pnl"]["revenue"].sum()),
            f"{fcst['pnl']['revenue'].sum() / budget['pnl']['revenue'].sum() - 1:+.1%} vs budget")
c[3].metric("FY EBITDA margin (fcst)", f"{fcst['pnl']['ebitda'].sum() / fcst['pnl']['revenue'].sum():.1%}")

t1, t2, t3, t4 = st.tabs(["Scenarios & forecast", "Variance & revenue bridge", "Opex drivers", "AI commentary check"])

with t1:
    fig = go.Figure()
    for s, p in scen.items():
        fig.add_scatter(x=p.index.astype(str), y=p["revenue"] / 1e6, name=f"{s} budget", line=dict(dash="dot"))
    fig.add_scatter(x=fcst["pnl"].index.astype(str), y=fcst["pnl"]["revenue"] / 1e6, name="Actual + forecast",
                    line=dict(width=3, color=COLORS.get("accent", "#38bdf8")))
    fig.update_layout(title="Monthly revenue ($M)", height=420)
    st.plotly_chart(apply_plotly_theme(fig), use_container_width=True)
    tbl = pd.DataFrame({s: p[["revenue", "gross_profit", "total_opex", "ebitda"]].sum() for s, p in scen.items()}).T
    tbl.loc["Forecast"] = fcst["pnl"][["revenue", "gross_profit", "total_opex", "ebitda"]].sum()
    tbl["ebitda_margin"] = tbl["ebitda"] / tbl["revenue"]
    st.dataframe(tbl.style.format({k: "${:,.0f}" for k in tbl.columns[:4]} | {"ebitda_margin": "{:.1%}"}),
                 use_container_width=True)

with t2:
    eff = bridge[["volume_effect", "mix_effect", "price_effect"]].sum()
    fig = go.Figure(go.Waterfall(
        x=["Budget", "Volume", "Mix", "Price", "Actual"],
        measure=["absolute", "relative", "relative", "relative", "total"],
        y=[var.at["revenue", "budget"] / 1e6, *(eff / 1e6).tolist(), 0]))
    fig.update_layout(title="YTD revenue bridge ($M)", height=420,
                      yaxis_range=[var.at["revenue", "budget"] / 1e6 * 0.95, var.at["revenue", "actual"] / 1e6 * 1.03])
    st.plotly_chart(apply_plotly_theme(fig), use_container_width=True)
    st.caption(f"Bridge reconciles exactly: max |volume + mix + price − total| = ${bridge['check'].abs().max():.2e}")
    st.dataframe(bridge.style.format("{:,.0f}"), use_container_width=True)
    st.subheader("P&L variance, YTD")
    st.dataframe(var.style.format({"budget": "${:,.0f}", "actual": "${:,.0f}", "variance": "${:,.0f}",
                                   "variance_pct": "{:+.1%}"}), use_container_width=True)

with t3:
    st.dataframe(opex.style.format("{:,.1f}"), use_container_width=True)
    fig = go.Figure()
    fig.add_bar(x=opex.index, y=opex["headcount_effect"] / 1e3, name="Headcount effect")
    fig.add_bar(x=opex.index, y=opex["rate_effect"] / 1e3, name="Cost-per-head effect")
    fig.update_layout(barmode="relative", title="People-cost variance by department ($K)", height=380)
    st.plotly_chart(apply_plotly_theme(fig), use_container_width=True)

with t4:
    st.markdown("Every figure in a draft must trace to an approved number at its displayed precision; "
                "unverified figures block release. Edit the draft to test the guardrail.")
    draft = template_draft(facts)
    mode = st.radio("Draft", ["Clean draft", "Draft with typical LLM slips"], horizontal=True)
    text = st.text_area("Commentary", draft if mode == "Clean draft" else corrupt(draft), height=180)
    checks = verify(text, facts)
    bad = checks[~checks["verified"]]
    if bad.empty:
        st.success(f"All {len(checks)} figures verified — releasable.")
    else:
        st.error(f"{len(bad)} of {len(checks)} figures do not match approved numbers — blocked: "
                 + ", ".join(bad["claim"]))
    st.dataframe(checks, use_container_width=True)
