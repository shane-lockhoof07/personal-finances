from fastapi import APIRouter, Depends, HTTPException
from psycopg2.extras import Json, RealDictCursor

from scripts.db import get_db_connection

from security.deps import MEMBER, VIEWER, current_user, has_role

router = APIRouter()

# Canonical default values for every editable preset. Keys must match the
# frontend preset registry in finances-ui/src/pages/Settings.vue exactly.
# These mirror the literals previously hardcoded in the consuming components,
# so behavior is identical until the user edits a value.
DEFAULT_SETTINGS = {
    # Net Worth -> Retirement Calculator
    "retirement.currentInvestments": 50000,
    "retirement.monthlyContribution": 1000,
    "retirement.rateOfReturn": 8,
    "retirement.inflationRate": 2.5,
    "retirement.withdrawalRate": 4,
    "retirement.mortgage": 400000,
    "retirement.foodMonthly": 800,
    "retirement.travelInternational": 5000,
    "retirement.travelDomestic": 3000,
    "retirement.hobbies": 5000,
    "retirement.otherSpending": 10000,
    "retirement.buffer": 20,
    "retirement.homeInsuranceAnnual": 1800,
    "retirement.propertyTaxRate": 1.1,
    # Net Worth -> Net Worth Prediction
    "prediction.monthlyContribution": 1000,
    "prediction.returnRates": [3, 5, 7, 9, 11],
    "prediction.endYear": 2060,
    "prediction.stockValueMultipliers": [0.5, 0.75, 1.0, 1.25, 1.5],
    "prediction.ipoShareValue": 10,
    "prediction.ipoYear": 2032,
    "prediction.annualStockGrowth": 7,
    # Net Worth -> Stock Vesting: persisted price per share, keyed by company
    # name, e.g. {"Acme": 12.5}. Companies with no entry use a UI fallback.
    "stockVesting.pricePerShare": {},
    # Budget
    "budget.smallCategoryThreshold": 300,
    # Spending Info -> Past N Months Financial Overview
    "spending.past12MonthsCount": 12,
    "spending.incomeCutoff": 5000,
    # Big Money Transfers -> Money Transfers
    "moneyTransfers.types": ["Venmo", "PayPal", "Cash", "Other"],
    # 'outflow': positive = outflow, negative = inflow. 'inflow': the reverse.
    "moneyTransfers.netMode": "outflow",
    # Categorize Transactions -> Upload Transactions card dropdown
    "cards.owned": [
        "Discover",
        "Capital One Venture",
        "Capital One Venture X",
        "Citi Custom",
        "Citi Double",
        "AMEX Blue",
        "AMEX Delta",
        "Wells Fargo",
        "Bilt",
    ],
    # Year selectors (Spending Info / Net Worth / Big Money Transfers)
    "general.yearRangeStart": 2025,
    # Big Money Transfers -> Income charts
    "income.rollingMonths": 12,
    "income.byYearStart": 2025,
    # Big Money Transfers -> Rent charts
    "rent.rollingMonths": 12,
    "rent.byYearStart": 2025,
    # App-wide color palettes
    "colors.budgetPalette": [
        "#c5c7ff", "#aae4bb", "#e198a8", "#80e1e2", "#ffcbf5", "#87e3ff",
        "#a0b187", "#b1a5d1", "#ffd2bc", "#d0f7ff", "#f2e0ff", "#fffae0",
        "#8eb0c8", "#b2a8b4", "#fffbfb", "#a4aea4",
    ],
    "colors.predictionScenarios": ["#e74c3c", "#f39c12", "#2ecc71", "#3498db", "#9b59b6"],
    "colors.netWorthStacked": ["#74b9ff", "#55efc4"],
    # Settings -> Backup & Restore -> Scheduled backups. Read by the APScheduler
    # job in scheduler.py to build its cron trigger.
    "backup.enabled": True,
    "backup.frequency": "daily",   # "daily" | "weekly"
    "backup.hour": 3,              # 0-23, local server time
    "backup.dayOfWeek": 0,        # 0=Monday .. 6=Sunday (used when weekly)
    "backup.retention": 14,       # number of backups to keep
}

# Settings keys that affect the scheduled-backup job; changing any of these via
# PATCH triggers a live reschedule.
BACKUP_SCHEDULE_KEYS = {
    "backup.enabled",
    "backup.frequency",
    "backup.hour",
    "backup.dayOfWeek",
}


def _load_settings(cur):
    """Return defaults overlaid with any stored values, plus the defaults map."""
    cur.execute("SELECT key, value FROM settings")
    stored = {row["key"]: row["value"] for row in cur.fetchall()}

    values = dict(DEFAULT_SETTINGS)
    for key, value in stored.items():
        # Only surface stored keys we still recognize as presets.
        if key in DEFAULT_SETTINGS:
            values[key] = value

    return {"values": values, "defaults": DEFAULT_SETTINGS}


def get_setting(cur, key, default=None):
    """Fetch a single preset value (stored override or its registered default).

    Reusable by other routers that need a preset to drive server-side logic.
    Accepts any cursor; uses a fresh RealDictCursor-independent read.
    """
    fallback = DEFAULT_SETTINGS.get(key, default)
    cur.execute("SELECT value FROM settings WHERE key = %s", (key,))
    row = cur.fetchone()
    if row is None:
        return fallback
    # Support both tuple and dict-style cursors.
    return row["value"] if isinstance(row, dict) else row[0]


@router.get("/settings", dependencies=[VIEWER])
def get_settings(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return _load_settings(cur)


@router.patch("/settings", dependencies=[MEMBER])
def update_settings(data: dict, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    # Presets are for members; the backup schedule is an admin's.
    if any(k.startswith("backup.") for k in data) and not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Only an admin can change the backup schedule")
    touched_backup_schedule = False
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        for key, value in data.items():
            # Ignore unknown keys so the table only ever holds real presets.
            if key not in DEFAULT_SETTINGS:
                continue
            if key in BACKUP_SCHEDULE_KEYS:
                touched_backup_schedule = True
            cur.execute(
                """
                INSERT INTO settings (key, value) VALUES (%s, %s)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """,
                (key, Json(value)),
            )
        conn.commit()

        result = _load_settings(cur)

    # If a backup-schedule preset changed, reschedule the job so it takes effect
    # without an API restart. Best-effort: never fail the settings save over it.
    if touched_backup_schedule:
        try:
            from scheduler import reschedule_backup_job
            reschedule_backup_job()
        except Exception:
            import logging

            logging.getLogger("finances.settings").exception("rescheduling backups failed")

    return result
