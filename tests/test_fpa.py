import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from commentary import build_facts, corrupt, template_draft, verify  # noqa: E402
from config import ACTUALS_THROUGH_MONTH  # noqa: E402
from planning import build_version, month_list, reforecast, simulate_actuals  # noqa: E402
from variance import opex_drivers, pnl_variance, revenue_bridge  # noqa: E402


@pytest.fixture(scope="module")
def model():
    budget = build_version("Base")
    actuals = simulate_actuals(budget)
    fcst = reforecast(actuals, budget)
    ytd = month_list(ACTUALS_THROUGH_MONTH)
    var = pnl_variance(budget["pnl"], actuals["pnl"], ytd)
    bridge = revenue_bridge(budget["revenue"], actuals["revenue"], ytd)
    opex = opex_drivers(budget["opex"], actuals["opex"], ytd)
    facts = build_facts(var, bridge, opex, fcst["pnl"], budget["pnl"])
    return dict(budget=budget, actuals=actuals, fcst=fcst, ytd=ytd, var=var, bridge=bridge, opex=opex, facts=facts)


def test_pnl_identities(model):
    p = model["budget"]["pnl"]
    assert np.allclose(p["gross_profit"], p["revenue"] - p["cogs"])
    assert np.allclose(p["ebitda"], p["gross_profit"] - p["total_opex"])


def test_bridge_reconciles_exactly(model):
    b = model["bridge"]
    assert b["check"].abs().max() < 1e-6
    total = b[["volume_effect", "mix_effect", "price_effect"]].sum().sum()
    assert total == pytest.approx(model["var"].at["revenue", "variance"], abs=1e-4)


def test_scenarios_ordered():
    rev = {s: build_version(s)["pnl"]["revenue"].sum() for s in ("Downside", "Base", "Upside")}
    assert rev["Downside"] < rev["Base"] < rev["Upside"]


def test_forecast_equals_actuals_in_closed_months(model):
    a, f = model["actuals"]["pnl"], model["fcst"]["pnl"]
    closed = a.index
    assert np.allclose(f.loc[closed, "revenue"], a["revenue"])
    assert np.allclose(f.loc[closed, "ebitda"], a["ebitda"])
    assert len(f) == 12


def test_opex_decomposition_sums(model):
    o = model["opex"]
    assert np.allclose(o["headcount_effect"] + o["rate_effect"], o["people_cost_variance"], atol=1e-6)


def test_clean_draft_fully_verified(model):
    checks = verify(template_draft(model["facts"]), model["facts"])
    assert len(checks) >= 15 and checks["verified"].all()


def test_verifier_catches_llm_slips(model):
    checks = verify(corrupt(template_draft(model["facts"])), model["facts"])
    assert (~checks["verified"]).sum() == 3


def test_verifier_catches_fabricated_and_sign_flip(model):
    facts = model["facts"]
    assert not verify("Revenue grew to $999.9M.", facts)["verified"].all()
    rev = [f for f in facts if f.key == "rev_actual"][0].value
    assert verify(f"Revenue was ${rev / 1e6:.1f}M.", facts)["verified"].all()
    assert not verify(f"Revenue was -${rev / 1e6:.1f}M.", facts)["verified"].all()
