"""
kpi_utils.py
Parsing and computation helpers for the Hospital KPI Dashboard.

These functions turn messy, human-entered spreadsheet text
(e.g. ">=150/day", "1-2/day", "75:25:00", "8%", "Monitor")
into numbers we can chart, plus a status (on-track / off-track / informational).
"""

import re
import pandas as pd
import numpy as np

# Targets containing these words have no numeric meaning - treat as informational only
NON_NUMERIC_TARGET_KEYWORDS = ["monitor", "track only"]


def _clean_number_string(s: str) -> str:
    """Remove currency symbols, commas (incl. Indian lakh-style), units, and whitespace."""
    s = s.strip()
    s = s.replace(",", "")
    s = re.sub(r"\b(rs\.?|inr)\b", "", s, flags=re.IGNORECASE)
    s = s.replace("₹", "")
    return s.strip()


def parse_value(raw):
    """
    Parse a 'Today' / 'MTD' / 'Last Month' cell into a float.
    Handles: plain numbers, '98%', '3.5 hrs', '10 min', '5 days', '1' etc.
    Returns np.nan if not parseable as a single number (e.g. '75:25:00' ratio cells).
    """
    if pd.isna(raw):
        return np.nan
    if isinstance(raw, (int, float)):
        return float(raw)

    s = str(raw).strip()
    if s == "":
        return np.nan

    # Ratio-style values like "75:25:00" aren't single numbers
    if re.match(r"^\d+\s*:\s*\d+", s):
        return np.nan

    s_clean = _clean_number_string(s)
    is_percent = "%" in s_clean
    s_clean = s_clean.replace("%", "")

    # strip trailing units like 'hrs', 'hr', 'min', 'days', 'day'
    s_clean = re.sub(r"(hrs?|mins?|days?)\b", "", s_clean, flags=re.IGNORECASE).strip()

    match = re.search(r"-?\d+(\.\d+)?", s_clean)
    if not match:
        return np.nan

    val = float(match.group())
    return val  # NOTE: we keep percent as the raw number (e.g. 98 for 98%), not 0.98


def parse_target(raw):
    """
    Parse a 'Target' cell into a dict describing the comparison rule:
      {
        'kind': 'gte' | 'lte' | 'eq' | 'range' | 'info',
        'value': float or None,        # primary threshold (for gte/lte/eq)
        'low': float, 'high': float,   # for range
        'display': original string
      }
    Examples handled:
      '>=150/day'      -> gte 150
      '<=3.5 days'     -> lte 3.5
      '>=8%'           -> gte 8
      '1-2/day'        -> range 1-2
      '10-15/day%'     -> range 10-15
      '8-15/day'       -> range 8-15
      '100%'           -> eq 100
      '0'              -> eq 0
      'Monitor'        -> info
      'Track Only'     -> info
      '<=15 min'       -> lte 15
      '>=8,00,000'     -> gte 800000
      '1-5,00,000'     -> range 1-500000  (ambiguous Indian-format edge case, see note below)
    """
    display = "" if pd.isna(raw) else str(raw).strip()
    result = {"kind": "info", "value": None, "low": None, "high": None, "display": display}

    if display == "":
        return result

    lower = display.lower()
    if any(k in lower for k in NON_NUMERIC_TARGET_KEYWORDS):
        return result

    # Ratio targets like "Monitor" already caught; pure ratio numeric targets aren't in this dataset's
    # Target column, so no special handling needed here.

    s = _clean_number_string(display)
    is_percent = "%" in s
    s_nopct = s.replace("%", "")
    s_nopct = re.sub(r"/\s*(day|month|week)\b", "", s_nopct, flags=re.IGNORECASE)
    s_nopct = re.sub(r"\b(hrs?|mins?|days?)\b", "", s_nopct, flags=re.IGNORECASE).strip()

    # >=, <=, >, or <
    m = re.match(r"^(>=|<=|>|<)\s*(-?\d+(\.\d+)?)$", s_nopct)
    if m:
        op, num = m.group(1), float(m.group(2))
        result["kind"] = "gte" if op in (">=", ">") else "lte"
        result["value"] = num
        return result

    # Range like "1-2", "10-15", "8-15", "1.5-5"
    m = re.match(r"^(-?\d+(\.\d+)?)\s*-\s*(-?\d+(\.\d+)?)$", s_nopct)
    if m:
        low, high = float(m.group(1)), float(m.group(3))
        result["kind"] = "range"
        result["low"] = low
        result["high"] = high
        return result

    # Plain number e.g. "100", "0"
    m = re.match(r"^(-?\d+(\.\d+)?)$", s_nopct)
    if m:
        result["kind"] = "eq"
        result["value"] = float(m.group(1))
        return result

    # Anything else we couldn't confidently parse -> informational
    return result


def compute_achievement(today_val, target_info):
    """
    Given a parsed numeric value and a parsed target dict, return:
      (achievement_pct or None, status) where status in {'on_track','off_track','info','na'}

    achievement_pct is expressed as % of target reached, capped at a sane display range.
    For 'lte' targets (lower is better, e.g. cancellation rate), achievement is inverted
    so 100%+ still means "doing well".
    """
    if target_info["kind"] == "info":
        return None, "info"

    if today_val is None or (isinstance(today_val, float) and np.isnan(today_val)):
        return None, "na"

    kind = target_info["kind"]

    if kind == "gte":
        tgt = target_info["value"]
        if tgt == 0:
            return None, "info"
        pct = (today_val / tgt) * 100
        status = "on_track" if today_val >= tgt else "off_track"
        return pct, status

    if kind == "lte":
        tgt = target_info["value"]
        if tgt == 0:
            # e.g. target "0 hrs/day" downtime - any value > 0 is off track
            status = "on_track" if today_val <= 0 else "off_track"
            return None, status
        # Lower is better: invert so being well under target shows >100% achievement
        pct = (tgt / today_val) * 100 if today_val > 0 else 100.0
        status = "on_track" if today_val <= tgt else "off_track"
        return pct, status

    if kind == "eq":
        tgt = target_info["value"]
        if tgt == 0:
            status = "on_track" if today_val == 0 else "off_track"
            return None, status
        pct = (today_val / tgt) * 100
        status = "on_track" if abs(today_val - tgt) < 1e-9 else "off_track"
        return pct, status

    if kind == "range":
        low, high = target_info["low"], target_info["high"]
        mid = (low + high) / 2
        pct = (today_val / mid) * 100 if mid != 0 else None
        status = "on_track" if low <= today_val <= high else "off_track"
        return pct, status

    return None, "info"


def enrich_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Take the raw sheet dataframe and add parsed/derived columns:
      Today_num, MTD_num, Last Month_num, Target_parsed (dict), Achievement_pct, Status
    """
    df = df.copy()

    # Normalize column names (strip whitespace, handle minor variations)
    df.columns = [str(c).strip() for c in df.columns]

    required_cols = ["Department", "Particulars", "Today", "MTD", "Target", "Last Month"]
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing expected columns: {missing}. Found: {df.columns.tolist()}")

    df["Today_num"] = df["Today"].apply(parse_value)
    df["MTD_num"] = df["MTD"].apply(parse_value)
    df["LastMonth_num"] = df["Last Month"].apply(parse_value)

    target_parsed = df["Target"].apply(parse_target)
    df["Target_kind"] = target_parsed.apply(lambda d: d["kind"])
    df["Target_value"] = target_parsed.apply(lambda d: d["value"])
    df["Target_low"] = target_parsed.apply(lambda d: d["low"])
    df["Target_high"] = target_parsed.apply(lambda d: d["high"])

    achievements = [
        compute_achievement(row["Today_num"], t)
        for row, t in zip(df.to_dict("records"), target_parsed)
    ]
    df["Achievement_pct"] = [a[0] for a in achievements]
    df["Status"] = [a[1] for a in achievements]

    # Month-over-month change (MTD vs Last Month), where both are clean numbers
    df["MoM_change_pct"] = np.where(
        (df["LastMonth_num"].notna()) & (df["LastMonth_num"] != 0) & (df["MTD_num"].notna()),
        ((df["MTD_num"] - df["LastMonth_num"]) / df["LastMonth_num"]) * 100,
        np.nan,
    )

    return df
