"""Build Budget / Actual / Forecast versions, run variance analysis, draft and verify commentary, export Excel."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from commentary import build_facts, corrupt, llm_draft, template_draft, verify
from config import ACTUALS_THROUGH_MONTH, OUTPUTS, SCENARIOS
from planning import build_version, month_list, reforecast, simulate_actuals
from variance import opex_drivers, pnl_variance, revenue_bridge


def main() -> None:
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    budget = build_version("Base")
    actuals = simulate_actuals(budget)
    fcst = reforecast(actuals, budget)
    ytd = month_list(ACTUALS_THROUGH_MONTH)

    var = pnl_variance(budget["pnl"], actuals["pnl"], ytd)
    bridge = revenue_bridge(budget["revenue"], actuals["revenue"], ytd)
    opex = opex_drivers(budget["opex"], actuals["opex"], ytd)
    scen = pd.DataFrame({s: build_version(s)["pnl"][["revenue", "gross_profit", "total_opex", "ebitda"]].sum()
                         for s in SCENARIOS}).T
    scen.loc["Forecast (Actuals + reforecast)"] = fcst["pnl"][["revenue", "gross_profit", "total_opex", "ebitda"]].sum()
    scen["ebitda_margin"] = scen["ebitda"] / scen["revenue"]

    facts = build_facts(var, bridge, opex, fcst["pnl"], budget["pnl"])
    draft = llm_draft(facts) or template_draft(facts)
    checks = verify(draft, facts)
    bad = corrupt(draft)
    bad_checks = verify(bad, facts)

    # Artifacts
    for name, ver in (("budget", budget), ("actuals", actuals), ("forecast", fcst)):
        p = ver["pnl"].copy()
        p.index = p.index.astype(str)
        p.to_csv(OUTPUTS / f"pnl_{name}.csv")
    cube = budget["revenue"].assign(version="Budget")
    cube = pd.concat([cube, fcst["revenue"].assign(version="Forecast")])
    cube["month"] = cube["month"].astype(str)
    cube.to_csv(OUTPUTS / "revenue_cube.csv", index=False)
    var.to_csv(OUTPUTS / "pnl_variance_ytd.csv")
    bridge.to_csv(OUTPUTS / "revenue_bridge_ytd.csv")
    opex.to_csv(OUTPUTS / "opex_drivers_ytd.csv")
    scen.to_csv(OUTPUTS / "scenarios_fy.csv")
    checks.to_csv(OUTPUTS / "commentary_checks.csv", index=False)
    bad_checks.to_csv(OUTPUTS / "commentary_checks_corrupted.csv", index=False)
    (OUTPUTS / "commentary.md").write_text(draft, encoding="utf-8")
    (OUTPUTS / "commentary_corrupted_demo.md").write_text(bad, encoding="utf-8")
    meta = dict(
        ytd_months=len(ytd), commentary_claims=len(checks), commentary_verified=int(checks["verified"].sum()),
        commentary_released=bool(checks["verified"].all()), corrupted_claims=len(bad_checks),
        corrupted_flagged=int((~bad_checks["verified"]).sum()),
        drafter="llm" if os.environ.get("OPENAI_API_KEY") else "template",
        bridge_check_max_abs=float(bridge["check"].abs().max()),
        rev_var=float(var.at["revenue", "variance"]), rev_var_pct=float(var.at["revenue", "variance_pct"]),
        ebitda_var=float(var.at["ebitda", "variance"]), ebitda_var_pct=float(var.at["ebitda", "variance_pct"]),
        volume=float(bridge["volume_effect"].sum()), mix=float(bridge["mix_effect"].sum()),
        price=float(bridge["price_effect"].sum()),
        fy_rev_fcst=float(fcst["pnl"]["revenue"].sum()), fy_rev_budget=float(budget["pnl"]["revenue"].sum()),
        fy_ebitda_fcst=float(fcst["pnl"]["ebitda"].sum()), fy_ebitda_budget=float(budget["pnl"]["ebitda"].sum()),
    )
    (OUTPUTS / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    with pd.ExcelWriter(OUTPUTS / "fpa_planning_pack.xlsx", engine="openpyxl") as xw:
        scen.to_excel(xw, sheet_name="Scenarios_FY")
        var.to_excel(xw, sheet_name="PnL_Variance_YTD")
        bridge.to_excel(xw, sheet_name="Revenue_Bridge_YTD")
        opex.to_excel(xw, sheet_name="Opex_Drivers_YTD")
        for name, ver in (("Budget", budget), ("Actuals", actuals), ("Forecast", fcst)):
            p = ver["pnl"].copy()
            p.index = p.index.astype(str)
            p.to_excel(xw, sheet_name=f"PnL_{name}")
        pd.DataFrame({"commentary": [draft]}).to_excel(xw, sheet_name="Commentary", index=False)
        checks.to_excel(xw, sheet_name="Commentary_Checks", index=False)

    # Revenue bridge waterfall image
    fig, ax = plt.subplots(figsize=(12, 6.75))
    fig.patch.set_facecolor("#0f1419")
    ax.set_facecolor("#1a2332")
    steps = [("Budget", meta["rev_var"] * 0 + var.at["revenue", "budget"]), ("Volume", meta["volume"]),
             ("Mix", meta["mix"]), ("Price", meta["price"]), ("Actual", var.at["revenue", "actual"])]
    run = 0.0
    for i, (lab, val) in enumerate(steps):
        if lab in ("Budget", "Actual"):
            ax.bar(i, val / 1e6, color="#38bdf8")
            run = val
        else:
            ax.bar(i, val / 1e6, bottom=run / 1e6 if val >= 0 else (run + val) / 1e6,
                   color="#34d399" if val >= 0 else "#f87171")
            if val < 0:
                ax.patches[-1].set_height(-val / 1e6)
            run += val
        ax.text(i, (run if lab not in ("Budget", "Actual") else val) / 1e6 + 0.3, f"{val / 1e6:+.1f}M"
                if lab not in ("Budget", "Actual") else f"{val / 1e6:.1f}M", ha="center", color="#e7ecf3")
    lo = min(var.at["revenue", "budget"], var.at["revenue", "actual"]) / 1e6
    ax.set_ylim(lo * 0.93, None)
    ax.set_xticks(range(len(steps)))
    ax.set_xticklabels([s[0] for s in steps], color="#e7ecf3")
    ax.tick_params(colors="#e7ecf3")
    for s in ax.spines.values():
        s.set_color("#243044")
    ax.set_title("YTD revenue bridge: budget to actual ($M), price / volume / mix", color="#e7ecf3", fontsize=14)
    fig.tight_layout()
    fig.savefig(OUTPUTS / "revenue_bridge.png", dpi=100, facecolor=fig.get_facecolor())

    print(draft, "\n")
    print(checks.to_string(index=False))
    print("corrupted draft flagged:", meta["corrupted_flagged"], "of", meta["corrupted_claims"])
    print(scen.round(0).to_string())


if __name__ == "__main__":
    main()
