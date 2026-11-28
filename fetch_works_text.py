"""Fetch the description text of construction (CPV 45) contract notices, to mine 'separate procurement' clauses.

python fetch_works_text.py FIN
"""
import json
import sys
import time
from pathlib import Path

from fetch_ted import post, OUT, SINCE

FIELDS = ["publication-number", "publication-date", "procedure-identifier", "buyer-name", "buyer-identifier",
          "classification-cpv", "title-proc", "description-proc", "description-lot", "title-lot", "buyer-city",
          "place-of-performance-city-proc", "place-of-performance-city-lot"]


def fetch(country):
    path = OUT / f"{country}_works_text.jsonl"
    q = (f"notice-type IN (cn-standard, cn-social, cn-desg, pin-only, pin-cfc-standard) AND buyer-country={country} "
         f"AND classification-cpv=45* AND publication-date>={SINCE}")
    body = {"query": q, "fields": FIELDS, "limit": 250, "paginationMode": "ITERATION"}
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        while True:
            d = post(body)
            for x in d.get("notices", []):
                x.pop("links", None)
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
                n += 1
            print(f"{country} works text: {n}/{d.get('totalNoticeCount')}", flush=True)
            tok = d.get("iterationNextToken")
            if not tok or not d.get("notices"):
                break
            body["iterationNextToken"] = tok
            time.sleep(1.0)
    path.with_suffix(".done").write_text(str(n))


if __name__ == "__main__":
    for c in sys.argv[1:] or ["FIN"]:
        fetch(c)
