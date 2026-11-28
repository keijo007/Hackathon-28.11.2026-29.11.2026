"""Project-name chain miner.

Public projects keep their name through their whole life: 'Koskenkorvan koulu' appears in the design
contract, the construction contract, and later in the furniture tender. Two notices from the same buyer
that share a RARE word (used in few titles nationally, not part of the buyer's own name) are very likely
the same project. Mining which purchase types follow which inside a project gives chains like
  design (71) -> construction (45) -> furniture (39)
with a typical lag, found automatically and checkable by eye.

python name_miner.py FIN
"""
import json
import sys
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

import playbooks as pb

DIVISION = {
    "03": "agricultural & forestry products", "09": "fuel & energy", "14": "mining products", "15": "food",
    "18": "clothing", "22": "printed matter", "24": "chemicals", "30": "office & IT equipment",
    "31": "electrical equipment & lighting", "32": "AV & telecom equipment", "33": "medical equipment",
    "34": "vehicles", "35": "security & defence equipment", "37": "sports & play equipment",
    "38": "lab & measuring instruments", "39": "furniture & interiors", "42": "industrial & kitchen machinery",
    "43": "construction machinery", "44": "construction materials", "45": "construction works",
    "48": "software", "50": "repair & maintenance", "51": "installation services", "55": "catering & hospitality",
    "60": "transport", "63": "transport support", "64": "telecom services", "65": "utilities",
    "66": "financial & insurance", "70": "real estate", "71": "architecture & engineering design",
    "72": "IT services", "73": "R&D", "75": "public administration", "76": "oil & gas services",
    "77": "grounds & forestry services", "79": "business services", "80": "education & training",
    "85": "health & social services", "90": "waste & cleaning", "92": "culture & sport services",
    "98": "other services",
}


def run(df, max_df=25, min_pairs=6):
    ev = df[df.group.isin(["cn", "pin"])].dropna(subset=["title", "pub_date", "cpv"]).copy()
    ev = ev.drop_duplicates(subset=["proc_id"], keep="first") if ev.proc_id.notna().any() else ev
    ev["div"] = ev.cpv.str[:2]
    pb.set_rare(pd.concat([df.title]), max_df=max_df)
    ev["names"] = [pb.name_tokens(t, b) for t, b in zip(ev.title, ev.buyer)]
    ev = ev[ev.names.map(bool)]
    ev["bkey"] = ev.buyer_id.fillna(ev.buyer_key)
    pairs = []
    for _, g in ev.groupby("bkey"):
        if len(g) < 2:
            continue
        g = g.sort_values("pub_date")
        inv = defaultdict(list)
        for i, ns in enumerate(g.names.values):
            for n in ns:
                inv[n].append(i)
        seen = set()
        rows = g.to_dict("records")
        for n, idxs in inv.items():
            if len(idxs) < 2 or len(idxs) > 8:  # a 'name' on many notices of one buyer is a program, not a project
                continue
            for x in range(len(idxs)):
                for y in range(x + 1, len(idxs)):
                    a, b = rows[idxs[x]], rows[idxs[y]]
                    if a["div"] == b["div"] or (a["pub_no"], b["pub_no"]) in seen:
                        continue
                    lag = (b["pub_date"] - a["pub_date"]).days
                    if lag <= 14:
                        continue  # published together = one package, not a chain
                    seen.add((a["pub_no"], b["pub_no"]))
                    pairs.append({"A": a["div"], "B": b["div"], "lag": lag, "name": n, "buyer": a["buyer"],
                                  "a_pub": a["pub_no"], "a_title": a["title"], "a_date": a["pub_date"], "a_type": a["notice_type"],
                                  "b_pub": b["pub_no"], "b_title": b["title"], "b_date": b["pub_date"], "b_type": b["notice_type"]})
    pairs = pd.DataFrame(pairs)
    fwd = pairs.groupby(["A", "B"]).agg(n=("lag", "size"), lag_median=("lag", "median"),
                                        lag_p25=("lag", lambda s: s.quantile(.25)), lag_p75=("lag", lambda s: s.quantile(.75)),
                                        projects=("name", "nunique")).reset_index()
    rev = fwd.set_index(["A", "B"]).n
    fwd["reverse_n"] = [rev.get((b, a), 0) for a, b in zip(fwd.A, fwd.B)]
    fwd["direction"] = (fwd.n + 1) / (fwd.reverse_n + 1)  # does A come before B, rather than after?
    fwd = fwd[(fwd.projects >= min_pairs)].sort_values("n", ascending=False)
    fwd["A_name"] = fwd.A.map(DIVISION)
    fwd["B_name"] = fwd.B.map(DIVISION)
    return pairs, fwd


if __name__ == "__main__":
    countries = sys.argv[1:] or ["FIN"]
    df = pd.read_pickle(f"data/{'_'.join(countries)}_notices.pkl")
    pairs, chains = run(df)
    tag = "_".join(countries)
    pairs.to_csv(f"out/name_pairs_{tag}.csv", index=False)
    chains.to_csv(f"out/name_chains_{tag}.csv", index=False)
    pd.set_option("display.width", 220)
    print(len(pairs), "named pairs;", len(chains), "chains with >=6 projects")
    print(chains[chains.direction >= 1.5].head(30)[["A", "A_name", "B", "B_name", "n", "projects", "reverse_n", "direction", "lag_median", "lag_p25", "lag_p75"]].to_string(index=False))
