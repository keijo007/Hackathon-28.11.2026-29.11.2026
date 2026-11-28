"""Download TED eForms notices for a country into JSONL (one file per notice group).

Usage: python fetch_ted.py FIN [SWE ...]
Uses the public TED Search API v3 (no key). Iteration pagination, 250 per page.
"""
import json
import sys
import time
from pathlib import Path

import urllib.request
import urllib.error

API = "https://api.ted.europa.eu/v3/notices/search"
OUT = Path(__file__).parent / "data" / "raw"
SINCE = "20231101"  # eForms became mandatory late Oct 2023

FIELDS = [
    "publication-number", "notice-type", "publication-date", "procedure-identifier",
    "buyer-name", "buyer-identifier", "buyer-country", "buyer-city",
    "classification-cpv", "title-proc", "procedure-type",
    "estimated-value-glo", "estimated-value-cur-glo", "estimated-value-lot",
    "framework-agreement-lot",
    "duration-period-value-lot", "duration-period-unit-lot",
    "contract-duration-start-date-lot", "contract-duration-end-date-lot",
    "renewal-maximum-lot", "renewal-description-lot", "option-description-lot",
    "contract-conclusion-date", "winner-name", "winner-identifier",
    "BT-759-LotResult", "received-submissions-type-code", "tender-value",
    "deadline-receipt-tender-date-lot", "change-reason-code",
    "BT-142-LotResult", "winner-selection-status", "title-lot",
]

GROUPS = {
    "cn": "notice-type IN (cn-standard, cn-social, cn-desg)",
    "can": "notice-type IN (can-standard, can-social, can-desg, can-tran)",
    "pin": "notice-type IN (pin-only, pin-cfc-standard, pin-cfc-social, pin-rtl, pin-buyer, pin-tran)",
    "mod": "notice-type IN (can-modif, veat)",
}


def post(body, tries=8):
    data = json.dumps(body).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(API, data=data, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                txt = r.read().decode()
            if txt.strip():
                return json.loads(txt)
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as e:
            print("  retry", i, type(e).__name__, str(e)[:80], flush=True)
        time.sleep(min(60, 2 ** i))
    raise RuntimeError("TED API kept failing")


def fetch(country, group):
    path = OUT / f"{country}_{group}.jsonl"
    if path.exists() and path.with_suffix(".done").exists():
        print(f"{path.name} already done")
        return
    q = f"{GROUPS[group]} AND buyer-country={country} AND publication-date>={SINCE}"
    body = {"query": q, "fields": FIELDS, "limit": 250, "paginationMode": "ITERATION"}
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        while True:
            d = post(body)
            for notice in d.get("notices", []):
                notice.pop("links", None)
                f.write(json.dumps(notice, ensure_ascii=False) + "\n")
                n += 1
            tok = d.get("iterationNextToken")
            print(f"{country} {group}: {n}/{d.get('totalNoticeCount')}", flush=True)
            if not tok or not d.get("notices"):
                break
            body["iterationNextToken"] = tok
            time.sleep(1.0)
    path.with_suffix(".done").write_text(str(n))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for c in sys.argv[1:] or ["FIN"]:
        for g in ["pin", "mod", "can", "cn"]:
            fetch(c, g)
