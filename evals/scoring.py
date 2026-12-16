"""Execution-result matching.

A prediction matches gold when, after normalising values (numbers rounded to 2 dp, midnight
timestamps -> dates, first-of-month dates and 'YYYY-MM' text -> 'YYYY-MM', numeric text -> numbers,
labels lower-cased without spaces/punctuation),
the two results have the same number of rows and every
gold column has a distinct predicted column with the same multiset of values. Row order and column
names/order are ignored, and extra predicted columns are allowed (e.g. a helpful count column).
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from decimal import Decimal

MONTH = re.compile(r"^(\d{4}-\d{2})(?:-01(?:[ T]00:00:00)?)?$")


def norm(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float, Decimal)):
        return f"{round(float(v), 2):.2f}"
    if isinstance(v, dt.datetime):
        if v.time() != dt.time(0):
            return v.isoformat()
        v = v.date()
    if isinstance(v, dt.date):  # month buckets: date_trunc('month', ts) == strftime(ts, '%Y-%m')
        return v.strftime("%Y-%m") if v.day == 1 else v.isoformat()
    t = str(v).strip()
    m = MONTH.match(t)
    if m:
        return m.group(1)
    try:  # numbers that came back as text, e.g. strftime(ts, '%Y') -> '2017'
        return f"{round(float(t), 2):.2f}"
    except ValueError:
        pass
    # model-invented labels: 'On Time' == 'on_time' == 'on-time'
    return re.sub(r"[^0-9a-z]", "", t.lower())


def columns_of(rows: list[tuple], ncols: int) -> list[Counter]:
    return [Counter(norm(r[j]) for r in rows) for j in range(ncols)]


def match(gold_rows, gold_ncols, pred_rows, pred_ncols) -> bool:
    if pred_rows is None or len(gold_rows) != len(pred_rows):
        return False
    g, p = columns_of(gold_rows, gold_ncols), columns_of(pred_rows, pred_ncols)
    used: set[int] = set()

    def assign(i: int) -> bool:  # backtracking: each gold column to a distinct pred column
        if i == len(g):
            return True
        for j, pc in enumerate(p):
            if j not in used and pc == g[i]:
                used.add(j)
                if assign(i + 1):
                    return True
                used.discard(j)
        return False

    return assign(0)
