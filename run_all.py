"""Run every playbook on every downloaded country and write one results file + case tables.

python run_all.py FIN SWE DNK NOR EST
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import chains
import playbooks as pb
from load import RAW, load_notices

warnings.filterwarnings("ignore")
OUT = Path(__file__).parent / "out"
DATA = Path(__file__).parent / "data"

CHAIN_RULES = [("71", ["45"]), ("45", ["39", "32", "38", "33", "37", "42"]), ("72", ["48"])]


def notices(c):
    pk = DATA / f"{c}_notices.pkl"
    if pk.exists():
        return pd.read_pickle(pk)
    df = load_notices([c])
    df.to_pickle(pk)
    return df


def f(x, n=3):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def country(c):
    df = notices(c)
    idx = pb.build_cn_index(df)
    pb.set_rare(df[df.title.notna()].drop_duplicates(["proc_id", "group"]).title)
    res = {"country": c, "notices": {k: int(v) for k, v in df.group.value_counts().items()}}

    # 1. breadcrumb chains
    links = chains.mine(df)
    links.to_csv(OUT / f"chain_links_{c}.csv", index=False)
    pb.set_rare(df[df.title.notna()].drop_duplicates(["proc_id", "group"]).title)
    prec = chains.precision(df, links, CHAIN_RULES, 730)
    pp = chains.project_pairs(links)
    rows = []
    for (a2, b2s), pr in zip(CHAIN_RULES, prec.itertuples()):
        s = pp[(pp.a_cpv2 == a2) & pp.b_cpv2.isin(b2s)]
        rows.append({"rule": pr.rule, "precursors": int(pr.precursors), "followed_2y": int(pr.followed),
                     "precision_2y": f(pr.precision), "projects": int(len(s)), "buyers": int(s.buyer.nunique()),
                     "lag_median": f(s.lag_days.median(), 0), "lag_p25": f(s.lag_days.quantile(.25), 0),
                     "lag_p75": f(s.lag_days.quantile(.75), 0)})
    res["chains"] = rows
    rules_df = chains.rules(links, min_projects=3)
    rad = chains.radar(df, links, CHAIN_RULES, rules_df)
    rad.to_csv(OUT / f"chain_radar_{c}.csv", index=False)
    res["chain_radar_open"] = int(len(rad))

    # 2. failed procurement -> re-tender (vs awarded control)
    fr = pb.failed_retender(df, idx)
    fr.to_csv(OUT / f"failed_{c}.csv", index=False)
    g = fr.groupby("all_failed")
    res["failed"] = {
        "n_failed": int(fr.all_failed.sum()), "rate_failed": f(fr[fr.all_failed].hit.mean()),
        "n_control": int((~fr.failed).sum()), "rate_control": f(fr[~fr.failed].hit.mean()),
        "lag_median": f(fr[fr.all_failed & fr.hit].lag_days.median(), 0),
    }

    # 3. PIN baseline (fair before/after)
    pins = df[(df.group == "pin") & (df.notice_type == "pin-only")].assign(proc_id=lambda x: x.pub_no, signal_date=lambda x: x.pub_date)
    res["pin"] = {k: f(v) if not isinstance(v, int) else v for k, v in pb.before_after(pins, idx).items()}

    # 4. expiry clock coverage of this year's calls
    p = pb.estimate_end(pb.procedures(df))
    rc = pb.expiry_recall(p, idx)
    rc.to_csv(OUT / f"recall_{c}.csv", index=False)
    h = rc[rc.hit]
    res["expiry"] = {"calls_2026": int(len(rc)), "on_clock": int(rc.hit.sum()), "share": f(rc.hit.mean()),
                     "warning_median": f(h.warning_days.median(), 0), "warning_p25": f(h.warning_days.quantile(.25), 0),
                     "warning_p75": f(h.warning_days.quantile(.75), 0),
                     "end_known_share": f(p[p.award_date.notna()].est_end.notna().mean())}
    a = p[p.bids.notna() & (p.bids > 0)]
    res["single_bid_share"] = f((a.bids == 1).mean())
    print(json.dumps(res, ensure_ascii=False), flush=True)
    return res


if __name__ == "__main__":
    cs = sys.argv[1:] or ["FIN"]
    allres = []
    for c in cs:
        if not (RAW / f"{c}_cn.done").exists():
            print("skip", c, "(download not finished)")
            continue
        allres.append(country(c))
    tag = "_".join(r["country"] for r in allres)
    (OUT / f"results_{tag}.json").write_text(json.dumps(allres, ensure_ascii=False, indent=1), encoding="utf-8")
