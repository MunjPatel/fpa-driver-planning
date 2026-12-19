"""AI-assisted management commentary with a numeric guardrail.

Flow: approved numbers -> fact sheet -> drafter (LLM if a key is configured, deterministic template otherwise)
-> verifier that extracts every figure in the draft and checks it against the fact sheet. A draft is releasable
only when every figure traces to an approved number; decisions stay with the FP&A owner.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

import pandas as pd


@dataclass
class Fact:
    key: str
    value: float
    kind: str  # "money" | "pct" | "count"
    label: str


def build_facts(var: pd.DataFrame, bridge: pd.DataFrame, opex: pd.DataFrame, fcst_pnl: pd.DataFrame,
                budget_pnl: pd.DataFrame) -> list[Fact]:
    f = [
        Fact("rev_actual", var.at["revenue", "actual"], "money", "YTD revenue"),
        Fact("rev_budget", var.at["revenue", "budget"], "money", "YTD budgeted revenue"),
        Fact("rev_var", var.at["revenue", "variance"], "money", "YTD revenue variance"),
        Fact("rev_var_pct", var.at["revenue", "variance_pct"], "pct", "YTD revenue variance %"),
        Fact("ebitda_actual", var.at["ebitda", "actual"], "money", "YTD EBITDA"),
        Fact("ebitda_var", var.at["ebitda", "variance"], "money", "YTD EBITDA variance"),
        Fact("ebitda_var_pct", var.at["ebitda", "variance_pct"], "pct", "YTD EBITDA variance %"),
        Fact("opex_var", var.at["total_opex", "variance"], "money", "YTD opex variance"),
        Fact("volume_effect", bridge["volume_effect"].sum(), "money", "volume effect"),
        Fact("mix_effect", bridge["mix_effect"].sum(), "money", "mix effect"),
        Fact("price_effect", bridge["price_effect"].sum(), "money", "price effect"),
        Fact("fy_rev_fcst", fcst_pnl["revenue"].sum(), "money", "FY revenue forecast"),
        Fact("fy_rev_budget", budget_pnl["revenue"].sum(), "money", "FY revenue budget"),
        Fact("fy_ebitda_fcst", fcst_pnl["ebitda"].sum(), "money", "FY EBITDA forecast"),
        Fact("fy_ebitda_budget", budget_pnl["ebitda"].sum(), "money", "FY EBITDA budget"),
        Fact("fy_ebitda_margin_fcst", fcst_pnl["ebitda"].sum() / fcst_pnl["revenue"].sum(), "pct", "FY EBITDA margin forecast"),
    ]
    top = bridge["total_variance"].abs().sort_values(ascending=False).index[:3]
    for i, (region, product) in enumerate(top, start=1):
        f.append(Fact(f"top{i}_var", bridge.at[(region, product), "total_variance"], "money", f"{region} {product} variance"))
        f.append(Fact(f"top{i}_name", 0.0, "label", f"{region} {product}"))
    for dept, r in opex.iterrows():
        k = dept.lower().replace("&", "")
        f.append(Fact(f"{k}_hc_effect", r["headcount_effect"], "money", f"{dept} headcount effect"))
        f.append(Fact(f"{k}_rate_effect", r["rate_effect"], "money", f"{dept} cost-per-head effect"))
        f.append(Fact(f"{k}_hc_gap", r["avg_headcount_actual"] - r["avg_headcount_budget"], "count",
                      f"{dept} avg headcount gap"))
    return f


def fmt_money(v: float) -> str:
    a = abs(v)
    s = f"${a / 1e6:.1f}M" if a >= 1e6 else f"${a / 1e3:.0f}K"
    return ("-" if v < 0 else "") + s


def fmt_pct(v: float) -> str:
    return f"{v * 100:.1f}%"


def template_draft(facts: list[Fact]) -> str:
    F = {x.key: x for x in facts}
    v = lambda k: F[k].value  # noqa: E731
    word = lambda x: "ahead of" if x >= 0 else "behind"  # noqa: E731
    lines = [
        f"Year-to-date revenue of {fmt_money(v('rev_actual'))} is {fmt_money(abs(v('rev_var')))} "
        f"({fmt_pct(abs(v('rev_var_pct')))}) {word(v('rev_var'))} budget.",
        f"The bridge: volume {fmt_money(v('volume_effect'))}, mix {fmt_money(v('mix_effect'))}, "
        f"and price {fmt_money(v('price_effect'))}.",
        f"The largest movers were {F['top1_name'].label} ({fmt_money(v('top1_var'))}), "
        f"{F['top2_name'].label} ({fmt_money(v('top2_var'))}) and {F['top3_name'].label} ({fmt_money(v('top3_var'))}).",
        f"YTD EBITDA of {fmt_money(v('ebitda_actual'))} is {fmt_money(abs(v('ebitda_var')))} "
        f"({fmt_pct(abs(v('ebitda_var_pct')))}) {word(v('ebitda_var'))} plan; R&D hiring is running "
        f"{abs(v('rd_hc_gap')):.1f} heads below plan on average ({fmt_money(v('rd_hc_effect'))}), while Sales "
        f"cost per head added {fmt_money(v('sales_rate_effect'))}.",
        f"The full-year forecast is {fmt_money(v('fy_rev_fcst'))} revenue vs {fmt_money(v('fy_rev_budget'))} budget and "
        f"{fmt_money(v('fy_ebitda_fcst'))} EBITDA ({fmt_pct(v('fy_ebitda_margin_fcst'))} margin) vs "
        f"{fmt_money(v('fy_ebitda_budget'))} budget.",
        "For FP&A decision: whether to hold EMEA discount levels, and whether to re-phase deferred R&D hires into Q4.",
    ]
    return " ".join(lines)


def llm_draft(facts: list[Fact]) -> str | None:
    """Optional: draft with an LLM if OPENAI_API_KEY is set. Output still goes through `verify`."""
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        return None
    import requests

    payload = {k.key: (k.label if k.kind == "label" else round(k.value, 4)) for k in facts}
    prompt = ("Write a 5-sentence CFO commentary on YTD performance vs budget and the full-year forecast. "
              "Use ONLY numbers from this JSON; format money as $X.XM or $XK and percentages with one decimal. "
              "Do not recommend decisions; list open decisions for FP&A instead.\n" + json.dumps(payload))
    r = requests.post("https://api.openai.com/v1/chat/completions", timeout=60,
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": prompt}],
                            "temperature": 0.2})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


NUM_RE = re.compile(r"(?P<neg>-)?\$(?P<money>\d+(?:\.\d+)?)(?P<unit>[MK])|(?P<pct>\d+(?:\.\d+)?)%|(?P<count>\d+\.\d+) heads")


def verify(text: str, facts: list[Fact]) -> pd.DataFrame:
    """Every figure in the text must match an approved fact at its displayed precision."""
    rows = []
    by_kind = {k: [f.value for f in facts if f.kind == k] for k in ("money", "pct", "count")}

    def matches(claimed: float, kind: str, tol: float, signed: bool) -> bool:
        # An explicit minus sign must match a negative fact; unsigned figures carry direction in words
        # ("ahead of", "behind"), so they may match either sign.
        vals = by_kind[kind]
        if kind == "pct":
            vals = [v * 100 for v in vals]
        if signed:
            return any(abs(-claimed - v) <= tol + 1e-9 for v in vals)
        return any(abs(claimed - abs(v)) <= tol + 1e-9 for v in vals)

    for m in NUM_RE.finditer(text):
        signed = bool(m.group("neg"))
        if m.group("money"):
            unit = 1e6 if m.group("unit") == "M" else 1e3
            claimed = float(m.group("money")) * unit
            ok = matches(claimed, "money", (0.05 if m.group("unit") == "M" else 0.5) * unit, signed)
            kind = "money"
        elif m.group("pct"):
            claimed = float(m.group("pct"))
            signed = text[max(0, m.start() - 1):m.start()] == "-"
            ok = matches(claimed, "pct", 0.05, signed)
            kind = "pct"
        else:
            claimed, kind = float(m.group("count")), "count"
            ok = matches(claimed, "count", 0.05, False)
        rows.append(dict(claim=("-" if signed and kind == "pct" else "") + m.group(0), kind=kind,
                         value=-claimed if signed else claimed, verified=ok))
    return pd.DataFrame(rows, columns=["claim", "kind", "value", "verified"])


def corrupt(text: str) -> str:
    """Simulate typical LLM slips for the demo: an invented figure, a mis-rounded %, and a flipped sign."""
    out = re.sub(r"(?<=mix )(-?)\$(\d+\.\d)M", lambda m: f"{m.group(1)}${float(m.group(2)) + 0.3:.1f}M", text, count=1)
    out = re.sub(r"\((\d+\.\d)%\)", lambda m: f"({float(m.group(1)) + 0.4:.1f}%)", out, count=1)
    return re.sub(r"(?<=price )\$", "-$", out, count=1)
