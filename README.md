# FP&A Driver Planning — Budget, Reforecast & Verified AI Commentary

A driver-based planning model, in the spirit of Anaplan, for a mid-size SaaS business. It covers three regions × three products and four departments. On top of the model it runs variance analysis and an **AI-assisted commentary workflow with a numeric guardrail**: every figure in a drafted narrative has to trace back to an approved number before the narrative can be released.

**Question:** Can a small planning model produce a defensible budget, a run-rate reforecast, and price/volume/mix explanations, and can AI-drafted management commentary be checked mechanically against source numbers instead of trusted blindly?

## Model

| Layer | Drivers / logic |
|---|---|
| Revenue | units × list price × (1 − discount), by region × product × month; regional unit growth |
| COGS | unit cost by product |
| Opex | headcount × loaded cost per head by department, monthly hiring plan, marketing programs as % of revenue, other fixed opex |
| Versions | Budget (Base / Upside / Downside scenarios), Actuals (months 1–9 closed), Forecast (actuals plus months 10–12 re-driven from the September run-rate, headcount gap, and pricing) |
| Variance | P&L variance with favorable/unfavorable flags; **price / volume / mix revenue bridge** that reconciles exactly; people-cost split into **headcount vs cost-per-head** effects |
| Commentary | fact sheet → drafter (deterministic template, or an LLM when `OPENAI_API_KEY` is set) → **verifier** that pulls out every `$`, `%`, and headcount figure and matches it, with sign, to an approved fact at the displayed precision |

## Results (FY2026, actuals through September)

- **YTD revenue:** $87.6M, which is $2.2M (+2.6%) ahead of budget. The bridge breaks this into volume −$1.3M, mix +$3.1M, and price +$0.4M, and reconciles to within $1.5e-9.
- **YTD EBITDA:** $16.6M, which is $2.0M (+13.8%) ahead of budget. Two people-cost drivers move against each other:
  - The R&D hiring lag (6 heads below plan on average) saved $945K.
  - The Sales commission overrun cost $607K.
- **FY forecast:** revenue of $119.0M vs a $116.0M budget, and EBITDA of $22.4M (18.8% margin) vs a $19.4M budget.
- **Scenario range for FY revenue:** $101.3M in the Downside case to $127.8M in the Upside case.
- **Commentary guardrail:**
  - Clean draft: all 20 figures verified, so it can be released.
  - Draft with typical LLM slips (one invented figure, one mis-rounded %, one flipped sign): all 3 slips flagged, so release is blocked.

Open decisions, such as EMEA discount levels and re-phasing deferred R&D hires, are listed for the FP&A owner rather than decided by the AI.

## Run

```bash
pip install -r requirements.txt
python scripts/run_mvp.py          # writes outputs/: P&L versions, variance, bridge, scenarios, commentary + checks, Excel pack, chart
streamlit run app/dashboard.py     # scenarios, bridge waterfall, opex drivers, live commentary checker
pytest -q                          # 8 tests: P&L identities, exact bridge, scenario ordering, closed-month lock, guardrail
```

## Layout

```
src/config.py       drivers, scenarios, fiscal calendar
src/planning.py     revenue/opex calc, versions, actuals simulation, reforecast
src/variance.py     P&L variance, price/volume/mix bridge, headcount vs rate split
src/commentary.py   fact sheet, template/LLM drafter, numeric verifier
scripts/run_mvp.py  end-to-end pipeline and Excel pack (outputs/fpa_planning_pack.xlsx)
app/dashboard.py    Streamlit dashboard
```

The data is synthetic and seeded for reproducibility. Actuals deviate from the budget in deliberate, explainable ways (volume shocks, deeper EMEA discounting, a mid-year Pro price increase, R&D hiring lag, a Sales commission overrun) so that the variance tools have a known answer to recover.
