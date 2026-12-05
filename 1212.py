"""Estimate concrete equivalent age from daily mean air temperatures.

Daily temperatures are Open-Meteo Archive API estimates for the grid cell
nearest Chung Yuan Christian University, Zhongli District.
"""

from datetime import date, timedelta
from math import exp


START_DATE = date(2026, 10, 28)
DAILY_MEAN_TEMPERATURES_C = [
    21.9, 23.1, 23.0, 22.7, 24.4, 23.6, 23.1,
    23.7, 24.1, 23.3, 23.2, 24.0, 19.7, 17.0,
    20.1, 22.2, 22.7, 22.6, 21.3, 21.3, 22.2,
    20.6, 16.3, 15.4, 16.0, 17.6, 19.6, 17.0,
    16.9, 19.0, 20.2, 19.3, 17.7, 17.7, 18.9,
]
INTERVAL_DAYS = 1.0
T0 = 1.0


def main() -> None:
    if not DAILY_MEAN_TEMPERATURES_C:
        raise ValueError("At least one daily mean temperature is required.")

    equivalent_age_days = 0.0
    print("Date,Mean temperature (C),Equivalent-age increment (days),Cumulative age (days)")

    for day_index, temperature_c in enumerate(DAILY_MEAN_TEMPERATURES_C):
        day = START_DATE + timedelta(days=day_index)
        temperature_factor = exp(
            13.65 - 4000 / (273 + temperature_c / T0)
        )
        increment_days = INTERVAL_DAYS * temperature_factor
        equivalent_age_days += increment_days
        print(
            f"{day.isoformat()},{temperature_c:.1f},"
            f"{increment_days:.3f},{equivalent_age_days:.3f}"
        )

    print(f"Days: {len(DAILY_MEAN_TEMPERATURES_C)}")
    print(f"Equivalent age: {equivalent_age_days:.3f} days")
    print(
        "Source: https://archive-api.open-meteo.com/v1/archive"
        "?latitude=24.957&longitude=121.240"
        "&start_date=2026-10-28&end_date=2026-12-01"
        "&daily=temperature_2m_mean&timezone=Asia%2FTaipei"
        "&temperature_unit=celsius"
    )


if __name__ == "__main__":
    main()