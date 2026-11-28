"""Breadcrumb chain miner.

A public project leaves a trail of notices that share its proper name: the design contract for
"Koivupuhdon koulu", then the construction contract, then "Koivupuhdon koulun irtokalustehankinta".
We find those trails automatically and learn which purchase types follow which:

  1. Proper names = rare title words (used in <= 25 titles in the whole corpus), not the buyer's own name.
  2. Link two notices of the SAME buyer that share a proper name and are >= 60 days apart.
  3. For every (earlier CPV division -> later CPV division) pair, count forward links and the same pair
     in reverse time. A real chain is directional: design (71) -> works (45) happens far more often
     than works -> design. Directionality = forward / backward.
  4. Rules with enough support and directionality become playbooks: "when you see A naming a project,
     expect B naming the same project in ~N days".

Everything is explainable: each prediction cites the shared name and the earlier notice.
"""
import sys
import warnings
from collections import defaultdict
from itertools import combinations

import numpy as np
import pandas as pd

import playbooks as pb

warnings.filterwarnings("ignore")

CPV2 = {
    "03": "agri products", "09": "fuel & energy", "14": "mining products", "15": "food", "18": "clothing", "19": "leather & textiles",
    "22": "printed matter", "24": "chemicals", "30": "office & IT machines", "31": "electrical & lighting",
    "32": "AV & telecom equipment", "33": "medical equipment", "34": "vehicles", "35": "security & defence equipment",
    "37": "sports & play equipment", "38": "lab & measuring instruments", "39": "furniture & interiors",
    "42": "industrial & kitchen machinery", "43": "construction machinery", "44": "construction materials",
    "45": "construction works", "48": "software", "50": "repair & maintenance", "51": "installation",
    "55": "catering & hotel", "60": "transport", "63": "logistics", "64": "post & telecom", "65": "utilities",
    "66": "finance & insurance", "70": "real estate", "71": "architecture & engineering", "72": "IT services",
    "73": "R&D", "75": "public administration", "76": "oil & gas services", "77": "grounds & forestry",
    "79": "business services & consulting", "80": "education & training", "85": "health & social",
    "90": "waste, cleaning & environment", "92": "culture & sport services", "98": "other services",
}
MIN_LAG, MAX_LAG = 60, 1100


def load(countries):
    frames = [pd.read_pickle(f"data/{c}_notices.pkl") for c in countries]
    return pd.concat(frames, ignore_index=True)


def mine(df):
    d = df[df.title.notna() & df.cpv2.notna()].copy()
    d = d.drop_duplicates(["proc_id", "group"]) if "proc_id" in d else d
    pb.set_rare(d.title)
    d["names"] = [pb.name_tokens(t, b) for t, b in zip(d.title, d.buyer)]
    d = d[d.names.map(len) > 0]
    d["bkey"] = d.buyer_id.fillna(d.buyer_key)
    links = []
    for _, g in d.groupby("bkey"):
        if len(g) < 2:
            continue
        # index by name so we only compare notices sharing a name
        by_name = defaultdict(list)
        for r in g.itertuples():
            for n in r.names:
                by_name[n].append(r)
        seen = set()
        for n, rs in by_name.items():
            if len(rs) > 40:  # a "name" this common inside one buyer is a place/area word, not a project
                continue
            for a, b in combinations(rs, 2):
                if a.proc_id is not None and a.proc_id == b.proc_id:
                    continue
                if a.pub_date > b.pub_date:
                    a, b = b, a
                lag = (b.pub_date - a.pub_date).days
                if not (MIN_LAG <= lag <= MAX_LAG):
                    continue
                key = (a.pub_no, b.pub_no)
                if key in seen:
                    continue
                seen.add(key)
                links.append({"buyer": a.buyer, "name": n,
                              "a_pub": a.pub_no, "a_date": a.pub_date, "a_group": a.group, "a_cpv": a.cpv, "a_cpv2": a.cpv2, "a_title": a.title,
                              "b_pub": b.pub_no, "b_date": b.pub_date, "b_group": b.group, "b_cpv": b.cpv, "b_cpv2": b.cpv2, "b_title": b.title,
                              "lag_days": lag, "country": a.country})
    return pd.DataFrame(links)


def project_pairs(links):
    """One row per (buyer, project name, A-type, B-type): the earliest A and the first B call that follows it."""
    l = links[links.b_group == "cn"].sort_values(["a_date", "b_date"])
    return l.drop_duplicates(["buyer", "name", "a_cpv2", "b_cpv2"])


def rules(links, min_projects=5):
    """Directional rules A -> B (B is a call for tenders), counted in distinct projects."""
    pp = project_pairs(links)
    fw = pp.groupby(["a_cpv2", "b_cpv2"]).agg(
        projects=("name", "size"), buyers=("buyer", "nunique"), lag_median=("lag_days", "median"),
        lag_p25=("lag_days", lambda s: s.quantile(.25)), lag_p75=("lag_days", lambda s: s.quantile(.75)))
    bw = pp.groupby(["b_cpv2", "a_cpv2"]).size()
    bw.index = bw.index.rename(["a_cpv2", "b_cpv2"])
    fw["backward"] = bw.reindex(fw.index).fillna(0).astype(int)
    fw["directionality"] = (fw.projects + 1) / (fw.backward + 1)
    fw = fw.reset_index()
    fw = fw[(fw.a_cpv2 != fw.b_cpv2) & (fw.projects >= min_projects)]
    fw["a_label"] = fw.a_cpv2.map(CPV2).fillna(fw.a_cpv2)
    fw["b_label"] = fw.b_cpv2.map(CPV2).fillna(fw.b_cpv2)
    return fw.sort_values(["directionality", "projects"], ascending=False)


if __name__ == "__main__":
    countries = sys.argv[1:] or ["FIN"]
    df = load(countries)
    links = mine(df)
    tag = "_".join(countries)
    links.to_csv(f"out/chain_links_{tag}.csv", index=False)
    r = rules(links)
    r.to_csv(f"out/chain_rules_{tag}.csv", index=False)
    print("links", len(links), "projects", links.name.nunique())
    pd.set_option("display.width", 250)
    print(r[r.directionality >= 2].head(40).to_string(index=False))
    print("checks:")
    print(r[r.a_cpv2.isin(["71", "45", "73", "79"])].head(30).to_string(index=False))


def precision(df, links, rule_pairs, horizon_days=730):
    """Of precursor notices (type A, naming a project, old enough to observe `horizon_days`),
    what share got a type-B call for tenders naming the same project within the horizon?"""
    d = df[df.title.notna() & df.cpv2.notna()].drop_duplicates(["proc_id", "group"])
    d = d.assign(names=[pb.name_tokens(t, b) for t, b in zip(d.title, d.buyer)])
    cutoff = pb.TODAY - pd.Timedelta(days=horizon_days)
    out = []
    for a2, b2s in rule_pairs:
        pre = d[(d.cpv2 == a2) & (d.names.map(len) > 0) & (d.pub_date <= cutoff)]
        pre = pre.drop_duplicates("proc_id")
        l = links[(links.a_cpv2 == a2) & links.b_cpv2.isin(b2s) & (links.b_group == "cn") & (links.lag_days <= horizon_days)]
        hit = pre.pub_no.isin(set(l.a_pub)) | pre.proc_id.isin(set(d[d.pub_no.isin(set(l.a_pub))].proc_id.dropna()))
        out.append({"rule": f"{a2} -> {'/'.join(b2s)}", "precursors": len(pre), "followed": int(hit.sum()),
                    "precision": round(hit.mean(), 3) if len(pre) else None})
    return pd.DataFrame(out)


def radar(df, links, rule_pairs, rules_df):
    """Open trails: a precursor (A) names a project, no B-type call naming it yet -> expect one in the learned window."""
    d = df[df.title.notna() & df.cpv2.notna()].drop_duplicates(["proc_id", "group"])
    d = d.assign(names=[pb.name_tokens(t, b) for t, b in zip(d.title, d.buyer)])
    d = d[d.names.map(len) > 0]
    out = []
    for a2, b2s in rule_pairs:
        st = rules_df[(rules_df.a_cpv2 == a2) & rules_df.b_cpv2.isin(b2s)]
        if st.empty:
            continue
        lo, hi = st.lag_p25.median(), st.lag_p75.median()
        pre = d[(d.cpv2 == a2) & (d.pub_date >= pb.TODAY - pd.Timedelta(days=hi))].drop_duplicates("proc_id")
        done = links[(links.a_cpv2 == a2) & links.b_cpv2.isin(b2s) & (links.b_group == "cn")]
        pre = pre[~pre.pub_no.isin(set(done.a_pub))]
        for r in pre.itertuples():
            # any B-type call naming the project, at any time, closes the trail
            later = d[(d.buyer_key == r.buyer_key) & d.cpv2.isin(b2s) & (d.group == "cn")]
            if any(r.names & n for n in later.names):
                continue
            out.append({"rule": f"{CPV2.get(a2, a2)} -> {'/'.join(CPV2.get(b, b) for b in b2s)}",
                        "buyer": r.buyer, "project_name": ", ".join(sorted(r.names)), "signal_pub": r.pub_no,
                        "signal_date": r.pub_date, "signal_title": r.title,
                        "expect_from": max(pb.TODAY, r.pub_date + pd.Timedelta(days=lo)), "expect_to": r.pub_date + pd.Timedelta(days=hi),
                        "why": f"'{r.title}' ({r.pub_no}, {r.pub_date.date()}) names the project; in past projects the "
                               f"{'/'.join(CPV2.get(b, b) for b in b2s)} call came {int(lo)}-{int(hi)} days later."})
    o = pd.DataFrame(out)
    return o[o.expect_to > pb.TODAY] if len(o) else o
