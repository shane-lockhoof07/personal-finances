"""
Fallbacks for the retirement calculations.

The values a household actually uses are Settings (retirement.*), editable in
the app; these apply only where a setting is missing.
"""

# Retirement Calculator Constants
WITHDRAWAL_RATE = 0.04  # 4% withdrawal rate
RETURN_RATE = 0.08  # 8% annual return rate
INFLATION_RATE = 0.025  # 2.5% inflation rate
TARGET_YEAR = 2060  # Target retirement year
DEFAULT_CURRENT_INVESTMENTS = 50000  # Default starting investment value
DEFAULT_MONTHLY_CONTRIBUTION = 1000  # Default monthly investment contribution

# Mortgage and Housing Constants
MORTGAGE = 400000  # Mortgage principal
MORTGAGE_TERM = 30 * 12  # 30 years in months
PROPERTY_TAX_RATE = 0.011  # 1.1% property tax rate
HOME_INSURANCE_ANNUAL = 1800  # Annual home insurance

# Spending Assumptions (Annual values unless noted)
FOOD_MONTHLY = 800  # Monthly food budget
TRAVEL_INTERNATIONAL = 5000  # Annual international travel
TRAVEL_DOMESTIC = 3000  # Annual domestic travel
HOBBIES = 5000  # Annual hobbies spending
OTHER_SPENDING = 10000  # Annual other spending
BUFFER = 0.20  # 20% buffer on expenses

# Mortgage Rate Scenarios
MORTGAGE_RATES = [2, 3, 4, 5, 6, 7]  # Different mortgage rate percentages to evaluate

# Assumption Names (for matching input data)
ASSUMPTIONS_TO_SUM = [
    "Food (Monthly)",
    "Travel (International)",
    "Travel (Domestic)",
    "Hobbies",
    "Other Spending"
]
