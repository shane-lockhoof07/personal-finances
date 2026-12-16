import math
from datetime import datetime
from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from scripts.db import get_db_connection
from constants import (
    ASSUMPTIONS_TO_SUM,
    BUFFER,
    DEFAULT_CURRENT_INVESTMENTS,
    FOOD_MONTHLY,
    HOBBIES,
    HOME_INSURANCE_ANNUAL,
    INFLATION_RATE,
    MORTGAGE,
    MORTGAGE_RATES,
    MORTGAGE_TERM,
    OTHER_SPENDING,
    PROPERTY_TAX_RATE,
    RETURN_RATE,
    TARGET_YEAR,
    TRAVEL_DOMESTIC,
    TRAVEL_INTERNATIONAL,
    WITHDRAWAL_RATE,
)

from security.deps import VIEWER

router = APIRouter()

current_year = datetime.now().year
years_diff = TARGET_YEAR - current_year


def defaults_from_settings(cur) -> Dict[str, float]:
    """The household's assumptions (Settings > retirement.*)."""
    from routers.settings import get_setting

    def g(key, fallback):
        try:
            return float(get_setting(cur, key, fallback))
        except (TypeError, ValueError):
            return float(fallback)

    return {
        "current_investments": g("retirement.currentInvestments", DEFAULT_CURRENT_INVESTMENTS),
        "rate_of_return": g("retirement.rateOfReturn", RETURN_RATE * 100),
        "inflation_rate": g("retirement.inflationRate", INFLATION_RATE * 100),
        "withdrawal_rate": g("retirement.withdrawalRate", WITHDRAWAL_RATE * 100),
        "mortgage": g("retirement.mortgage", MORTGAGE),
        "food_monthly": g("retirement.foodMonthly", FOOD_MONTHLY),
        "travel_international": g("retirement.travelInternational", TRAVEL_INTERNATIONAL),
        "travel_domestic": g("retirement.travelDomestic", TRAVEL_DOMESTIC),
        "hobbies": g("retirement.hobbies", HOBBIES),
        "other_spending": g("retirement.otherSpending", OTHER_SPENDING),
        "buffer": g("retirement.buffer", BUFFER * 100),
        "home_insurance_annual": g("retirement.homeInsuranceAnnual", HOME_INSURANCE_ANNUAL),
        "property_tax_rate": g("retirement.propertyTaxRate", PROPERTY_TAX_RATE * 100),
    }


FALLBACK_DEFAULTS = {
    "current_investments": DEFAULT_CURRENT_INVESTMENTS,
    "rate_of_return": RETURN_RATE * 100,
    "inflation_rate": INFLATION_RATE * 100,
    "withdrawal_rate": WITHDRAWAL_RATE * 100,
    "mortgage": MORTGAGE,
    "buffer": BUFFER * 100,
    "home_insurance_annual": HOME_INSURANCE_ANNUAL,
    "property_tax_rate": PROPERTY_TAX_RATE * 100,
}


def retirement_forecast(data: List[Dict[str, Any]], defaults: Dict[str, float] | None = None):
    d = {**FALLBACK_DEFAULTS, **(defaults or {})}
    inflation_rate = d["inflation_rate"] / 100
    expenses = 0
    mortgage = d["mortgage"]
    buffer = d["buffer"] / 100
    withdrawal_rate = d["withdrawal_rate"] / 100
    current_value = d["current_investments"]
    return_rate = d["rate_of_return"] / 100 / 12
    for ele in data:
        if ele["assumption"] == "Inflation Rate (%)":
            inflation_rate = float(ele["value"]) / 100
        elif ele["assumption"] == "Mortgage":
            mortgage = int(ele["value"])
        elif ele["assumption"] == "Buffer (%)":
            buffer = float(ele["value"]) / 100
        elif ele["assumption"] == "Withdrawal Rate (%)":
            withdrawal_rate = float(ele["value"]) / 100
        elif ele["assumption"] == "Rate of Return (%)":
            return_rate = float(ele["value"]) / 100 / 12
        elif ele["assumption"] == "Current Investments":
            current_value = float(ele["value"])
        elif ele["assumption"] in ASSUMPTIONS_TO_SUM:
            expenses += int(ele["value"])

    base_housing = d["property_tax_rate"] / 100 * mortgage / 12 + d["home_insurance_annual"] / 12
    expenses += base_housing
    expenses = expenses * (1 + buffer)
    fv = expenses * (1 + inflation_rate) ** years_diff
    pmt = (fv / withdrawal_rate - current_value * (1 + return_rate) ** (years_diff * 12)) / (
        ((1 + return_rate) ** (years_diff * 12) - 1) / (return_rate)
    ) + 0.005
    retirement = [
        {
            "row": "No Mortgage",
            "current_value": round(expenses, 0),
            "future_value": round(fv, 0),
            "nest_egg": round(fv / withdrawal_rate, 0),
            "pmt": round(pmt, 0),
        }
    ]

    for rate in MORTGAGE_RATES:
        conv_rate = rate / 100 / 12
        payment = mortgage * (conv_rate * (1 + conv_rate) ** MORTGAGE_TERM) / ((1 + conv_rate) ** MORTGAGE_TERM - 1)
        pv = expenses + payment * 12
        fv = pv * (1 + inflation_rate) ** years_diff
        pmt = (fv / withdrawal_rate - current_value * (1 + return_rate) ** (years_diff * 12)) / (
            ((1 + return_rate) ** (years_diff * 12) - 1) / (return_rate)
        ) + 0.005
        retirement.append(
            {
                "row": f"{rate}% Mortgage",
                "current_value": round(pv, 0),
                "future_value": round(fv, 0),
                "nest_egg": round(fv / withdrawal_rate, 0),
                "pmt": round(pmt, 0),
            }
        )

    headers = [
        {"title": "Mortgage Rate", "key": "row", "align": "center"},
        {"title": "Annual Expenses in Today's Dollars", "key": "current_value", "align": "center"},
        {"title": "Annual Expenses in 2060's Dollars", "key": "future_value", "align": "center"},
        {"title": "Nest Egg Needed in 2060", "key": "nest_egg", "align": "center"},
        {"title": "Monthly Contribution for Nest Egg in 2060", "key": "pmt", "align": "center"},
    ]
    return {"headers": headers, "data": retirement}


def retirement_coast(data: List[Dict[str, Any]], defaults: Dict[str, float] | None = None):
    d = {**FALLBACK_DEFAULTS, **(defaults or {})}
    retirement_data = retirement_forecast(data, d)
    return_rate = d["rate_of_return"] / 100 / 12
    current_year = datetime.now().year
    current_value = d["current_investments"]
    headers = [
        {"title": "Mortgage Rate", "key": "row", "align": "center"},
    ]
    for ele in data:
        if ele["assumption"] == "Current Investments":
            current_value = float(ele["value"])
        elif ele["assumption"] == "Rate of Return (%)":
            return_rate = float(ele["value"]) / 100 / 12

    if return_rate <= 0:
        return_rate = RETURN_RATE / 12

    data = []
    for row in retirement_data["data"]:
        # Round up to next 5-year increment
        year = math.ceil(current_year / 5) * 5
        new_row = {"row": row["row"]}
        while year <= TARGET_YEAR:
            year_diff = 2060 - year
            future_diff = (year - current_year) * 12
            pv = row["nest_egg"] / (1 + (return_rate * 12)) ** year_diff
            pmt = (pv - current_value * (1 + return_rate) ** future_diff) / (
                ((1 + return_rate) ** future_diff - 1) / (return_rate)
            ) + 0.005
            new_header = {"title": f"Coast Fire in {year}", "key": year, "align": "center"}
            if new_header not in headers:
                headers.append(new_header)
            new_row[year] = {
                "text": f"${pmt:,.0f} -> ${pv:,.0f}",
                "pmt": round(pmt, 2),
                # The nest egg on its own, so the page can format both numbers.
                "pv": round(pv, 2),
            }
            year += 5
        data.append(new_row)

    return {"headers": headers, "data": data}


@router.post("/retirement/forecast", dependencies=[VIEWER])
def get_retirment_forecast(data: List[Dict[str, Any]], conn=Depends(get_db_connection)):
    with conn.cursor() as cur:
        return retirement_forecast(data, defaults_from_settings(cur))


@router.post("/retirement/coast", dependencies=[VIEWER])
def get_retirment_coast(data: List[Dict[str, Any]], conn=Depends(get_db_connection)):
    with conn.cursor() as cur:
        return retirement_coast(data, defaults_from_settings(cur))


# python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
