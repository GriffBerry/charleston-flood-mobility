"""US federal holidays (5 U.S.C. 6103), with the Saturday/Sunday observance rule.

Generated in code and committed as the dbt seed `us_federal_holidays.csv`; a test checks the
seed matches this generator, so the table can't drift silently.
"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th (1-based) weekday (Mon=0) of a month; n=-1 for the last."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def observed(d: date) -> date:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def holidays(year: int) -> list[tuple[date, str]]:
    """Actual holiday dates for a year (observed dates are added by `table`)."""
    out = [
        (date(year, 1, 1), "New Year's Day"),
        (nth_weekday(year, 1, 0, 3), "Birthday of Martin Luther King, Jr."),
        (nth_weekday(year, 2, 0, 3), "Washington's Birthday"),
        (nth_weekday(year, 5, 0, -1), "Memorial Day"),
        (date(year, 7, 4), "Independence Day"),
        (nth_weekday(year, 9, 0, 1), "Labor Day"),
        (nth_weekday(year, 10, 0, 2), "Columbus Day"),
        (date(year, 11, 11), "Veterans Day"),
        (nth_weekday(year, 11, 3, 4), "Thanksgiving Day"),
        (date(year, 12, 25), "Christmas Day"),
    ]
    if year >= 2021:  # Juneteenth National Independence Day Act, signed 2021-06-17
        out.append((date(year, 6, 19), "Juneteenth National Independence Day"))
    return sorted(out)


def table(first_year: int, last_year: int) -> list[tuple[date, str, bool]]:
    """(date, name, is_observed_shift) rows: each holiday plus its observed weekday if moved."""
    rows: list[tuple[date, str, bool]] = []
    for y in range(first_year, last_year + 1):
        for d, name in holidays(y):
            rows.append((d, name, False))
            obs = observed(d)
            if obs != d:
                rows.append((obs, f"{name} (observed)", True))
    return sorted(rows)


def seed_csv(first_year: int = 2003, last_year: int = 2028) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["holiday_date", "holiday_name", "is_observed_shift"])
    for d, name, shifted in table(first_year, last_year):
        w.writerow([d.isoformat(), name, str(shifted).lower()])
    return buf.getvalue()
