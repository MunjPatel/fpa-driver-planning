"""Planning model configuration: dimensions, driver baselines, scenarios."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"

SEED = 11
FISCAL_YEAR = 2026
ACTUALS_THROUGH_MONTH = 9  # Jan-Sep closed; Oct-Dec forecast

REGIONS = ["North America", "EMEA", "APAC"]
PRODUCTS = ["Core", "Pro", "Enterprise"]
DEPARTMENTS = ["Sales", "Marketing", "R&D", "G&A"]

# Budget drivers (monthly)
BASE_UNITS = {  # units per month by region x product at Jan
    ("North America", "Core"): 10500, ("North America", "Pro"): 3750, ("North America", "Enterprise"): 400,
    ("EMEA", "Core"): 6500, ("EMEA", "Pro"): 2250, ("EMEA", "Enterprise"): 240,
    ("APAC", "Core"): 4500, ("APAC", "Pro"): 1300, ("APAC", "Enterprise"): 100,
}
LIST_PRICE = {"Core": 120.0, "Pro": 480.0, "Enterprise": 5200.0}
UNIT_COST = {"Core": 28.0, "Pro": 95.0, "Enterprise": 1150.0}
DISCOUNT = {"North America": 0.08, "EMEA": 0.10, "APAC": 0.12}
MONTHLY_UNIT_GROWTH = {"North America": 0.012, "EMEA": 0.010, "APAC": 0.020}

HEADCOUNT_JAN = {"Sales": 85, "Marketing": 30, "R&D": 120, "G&A": 40}
MONTHLY_HIRES = {"Sales": 2, "Marketing": 0.5, "R&D": 3, "G&A": 0.5}
LOADED_COST_PER_HEAD = {"Sales": 14_500.0, "Marketing": 13_000.0, "R&D": 17_500.0, "G&A": 12_000.0}
MARKETING_PROGRAM_PCT = 0.06
OTHER_OPEX_MONTHLY = 450_000.0

SCENARIOS = {
    "Base": dict(units=1.00, price=1.00, hires=1.00),
    "Upside": dict(units=1.08, price=1.02, hires=1.10),
    "Downside": dict(units=0.90, price=0.97, hires=0.60),
}
