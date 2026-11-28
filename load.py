"""Load raw TED JSONL into tidy per-notice and per-procedure tables."""
import json
import re
from pathlib import Path

import pandas as pd

# raw TED downloads: ./data/raw (written by fetch_ted.py); falls back to the sibling tender-radar folder
RAW = Path(__file__).parent / "data" / "raw"
if not RAW.exists():
    RAW = Path(__file__).parent.parent / "tender-radar" / "data" / "raw"
LANG_PREF = ["fin", "eng", "swe", "dan", "nor", "est", "deu"]

STOP = {"oy", "ab", "ltd", "oyj", "kuntayhtymä", "the", "of", "and", "ja", "och"}


def pick_lang(v):
    """TED multilingual dict -> one string (prefer local/English)."""
    if not isinstance(v, dict) or not v:
        return None
    for lang in LANG_PREF:
        if lang in v:
            x = v[lang]
            return x[0] if isinstance(x, list) else x
    x = next(iter(v.values()))
    return x[0] if isinstance(x, list) else x


def norm_name(s):
    if not s:
        return None
    s = s.lower()
    s = re.sub(r"[^\wåäöæøõü]+", " ", s)
    return " ".join(t for t in s.split() if t not in STOP) or None


def to_date(s):
    if not s:
        return pd.NaT
    return pd.to_datetime(str(s)[:10], errors="coerce")


def first(v):
    if isinstance(v, list):
        return v[0] if v else None
    return v


def months(value, unit):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    u = (unit or "").upper()
    if u.startswith("MON"):
        return v
    if u.startswith("YEAR"):
        return v * 12
    if u.startswith("DAY"):
        return v / 30.44
    if u.startswith("WEEK"):
        return v / 4.35
    return None


def lot_duration_months(r):
    vals = r.get("duration-period-value-lot") or []
    units = r.get("duration-period-unit-lot") or []
    out = []
    for i, v in enumerate(vals):
        u = units[i] if i < len(units) else (units[0] if units else None)
        m = months(v, u)
        if m and 0 < m <= 240:
            out.append(m)
    return max(out) if out else None


def max_date(v):
    ds = [to_date(x) for x in (v or [])]
    ds = [d for d in ds if pd.notna(d)]
    return max(ds) if ds else pd.NaT


def min_date(v):
    ds = [to_date(x) for x in (v or [])]
    ds = [d for d in ds if pd.notna(d)]
    return min(ds) if ds else pd.NaT


def bids(r):
    """Lowest 'tenders received' count over lots (1 = single bid somewhere)."""
    vals = r.get("BT-759-LotResult") or []
    codes = r.get("received-submissions-type-code") or []
    out = []
    if len(vals) == len(codes):
        out = [int(float(v)) for v, c in zip(vals, codes) if c == "tenders"]
    elif vals and not codes:
        out = [int(float(v)) for v in vals]
    return min(out) if out else None


YEAR_RANGE = re.compile(r"(20\d\d)\s*[-–—/]\s*(20\d\d|\d\d)\b")


def title_end_year(t):
    if not t:
        return None
    m = YEAR_RANGE.search(t)
    if not m:
        return None
    a, b = int(m.group(1)), m.group(2)
    b = int(b) if len(b) == 4 else 2000 + int(b)
    if a < b <= a + 12:
        return b
    return None


def load_notices(countries=("FIN",)):
    rows = []
    for c in countries:
        for g in ["pin", "mod", "can", "cn"]:
            p = RAW / f"{c}_{g}.jsonl"
            if not p.exists():
                continue
            for line in open(p, encoding="utf-8"):
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue  # partially written last line while a download is running
                cpvs = r.get("classification-cpv") or []
                title = pick_lang(r.get("title-proc"))
                bname = pick_lang(r.get("buyer-name"))
                winners = r.get("winner-name")
                wname = pick_lang(winners) if isinstance(winners, dict) else first(winners)
                rows.append({
                    "country": c,
                    "group": g,
                    "notice_type": r.get("notice-type"),
                    "pub_no": r.get("publication-number"),
                    "pub_date": to_date(r.get("publication-date")),
                    "proc_id": r.get("procedure-identifier"),
                    "buyer": bname,
                    "buyer_key": norm_name(bname),
                    "buyer_id": first(r.get("buyer-identifier")),
                    "cpv": cpvs[0] if cpvs else None,
                    "title": title,
                    "duration_m": lot_duration_months(r),
                    "start_date": min_date(r.get("contract-duration-start-date-lot")),
                    "end_date": max_date(r.get("contract-duration-end-date-lot")),
                    "conclusion_date": min_date(r.get("contract-conclusion-date")),
                    "renewal_max": first(r.get("renewal-maximum-lot")),
                    "option_desc": first(r.get("option-description-lot")) if isinstance(r.get("option-description-lot"), list) else pick_lang(r.get("option-description-lot")),
                    "framework": first(r.get("framework-agreement-lot")),
                    "est_value": pd.to_numeric(first(r.get("estimated-value-glo")) or first(r.get("estimated-value-lot")), errors="coerce"),
                    "tender_value": pd.to_numeric(first(r.get("tender-value")), errors="coerce"),
                    "winner": wname,
                    "winner_key": norm_name(wname),
                    "n_winners": len(winners.get(next(iter(winners)), [])) if isinstance(winners, dict) and winners else (len(winners) if isinstance(winners, list) else 0),
                    "bids": bids(r),
                    "lot_status": ",".join(sorted(set(r.get("BT-142-LotResult") or []))) or None,
                    "title_end_year": title_end_year(title),
                })
    df = pd.DataFrame(rows)
    df["cpv2"] = df["cpv"].str[:2]
    df["cpv3"] = df["cpv"].str[:3]
    df["cpv4"] = df["cpv"].str[:4]
    return df
