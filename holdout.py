"""Time machine: freeze the system on a past date, predict, then check what happened.

Everything is learned from notices published BEFORE the cutoff only: the proper-name vocabulary, the chain rules
(which purchase follows which, and after how many days), and the contract end dates. The predictions are then scored
against the calls for tenders published AFTER the cutoff. Nothing from after the cutoff is used to make a prediction.

  Chains  - rule types are fixed in advance (design -> construction, construction -> fit-out, IT -> software), or,
            with --mined, are whatever directional rules the miner finds in pre-cutoff notices. Lag windows are
            learned from pre-cutoff project pairs. Each project whose trail is still open at the cutoff becomes a
            prediction: "a <B> call naming <project> from <buyer>". Placebo: the same buyer and rule with a
            project name taken from a random precursor of a different buyer (chance that a name just turns up).
  Clock   - awarded contracts whose estimated end falls so that the whole re-tender window [end-270d, end+90d]
            lies inside the test period. Placebo: contracts of the same kind that are NOT due until much later,
            observed over the same period.

python holdout.py 2025-06-01 FIN SWE DNK NOR EST           # pre-registered rule types
python holdout.py 2025-06-01 FIN SWE DNK NOR EST --mined   # only the rules the miner found before the cutoff
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import chains
import playbooks as pb

warnings.filterwarnings("ignore")
OUT = Path(__file__).parent / "out"
DATA = Path(__file__).parent / "data"
MIN_PROJECTS, MIN_DIR = 5, 1.5
LOOKBACK = 540  # precursors published up to 18 months before the cutoff can still have an open trail


def stems(t):
    return {w.lower()[:6] for w in pb.WORD.findall(t or "")}


# Pre-registered rule types: the three chains a buyer would name without data (design -> build, build -> fit-out,
# IT consulting -> software). Their lag windows are still learned from pre-cutoff notices only.
FIXED = [("71", ["45"]), ("45", ["39", "32", "38", "33", "37", "42"]), ("72", ["48"])]


def one_per_project(p):
    """Several notices of the same buyer that share a project name (design, landscape design, HVAC design of
    "Söderkulla skola") are one project: keep one prediction per project, the earliest signal, a hit if any hit."""
    p = p.sort_values("signal_date").reset_index(drop=True)
    parent = list(range(len(p)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for _, g in p.groupby(["buyer_key", "a_cpv2"]):
        seen = {}
        for i, names in zip(g.index, g.names):
            for n in names:
                if n in seen:
                    parent[find(i)] = find(seen[n])
                else:
                    seen[n] = i
    p["project"] = [find(i) for i in range(len(p))]
    first = p.groupby("project").head(1).set_index("project")
    hits = p[p.hit].sort_values("call_date").groupby("project").head(1).set_index("project")
    cols = ["hit", "call_pub", "call_date", "call_title", "call_cpv"]
    first.loc[hits.index, cols] = hits[cols]
    first["placebo_hit"] = p.groupby("project").placebo_hit.any()
    first["n_signals"] = p.groupby("project").size()
    first["hit"] = first.hit.astype(bool)
    return first.reset_index(drop=True).drop(columns=["names"])


def chain_holdout(df, C, mode="fixed", seed=0):
    pre = df[df.pub_date < C]
    post = df[(df.pub_date >= C) & (df.group == "cn")].drop_duplicates("proc_id")
    links = chains.mine(pre)                       # also learns the proper-name vocabulary from pre-cutoff titles only
    allr = chains.rules(links, min_projects=1)
    if mode == "mined":
        rl = allr[(allr.projects >= MIN_PROJECTS) & (allr.directionality >= MIN_DIR)]
        plan = [(a2, sorted(set(g.b_cpv2))) for a2, g in rl.groupby("a_cpv2")]
    else:
        plan = FIXED
        rl = allr[pd.Series([any(a == x and b in y for x, y in FIXED) for a, b in zip(allr.a_cpv2, allr.b_cpv2)], index=allr.index)]
    d = pre[pre.title.notna() & pre.cpv2.notna()].drop_duplicates(["proc_id", "group"])
    d = d.assign(names=[pb.name_tokens(t, b) for t, b in zip(d.title, d.buyer)])
    d = d[d.names.map(len) > 0]
    post = post.assign(st=post.title.map(stems))
    rng = np.random.default_rng(seed)

    def first_call(r, names, b2s):
        pb_ = (post.buyer_key == r.buyer_key) | (post.buyer_id.notna() & (post.buyer_id == r.buyer_id))
        c = post[pb_ & post.cpv2.isin(b2s)]
        c = c.loc[np.array([bool(s & names) for s in c.st], dtype=bool)].sort_values("pub_date")
        return c.iloc[0] if len(c) else None

    preds = []
    for a2, b2s in plan:
        g = rl[(rl.a_cpv2 == a2) & rl.b_cpv2.isin(b2s)]
        pp = chains.project_pairs(links)
        pp = pp[(pp.a_cpv2 == a2) & pp.b_cpv2.isin(b2s)]
        lo, hi = (pp.lag_days.quantile(.25), pp.lag_days.quantile(.75)) if len(pp) >= 3 else (60, 730)
        src = d[(d.cpv2 == a2) & (d.pub_date >= C - pd.Timedelta(days=LOOKBACK))].sort_values("pub_date")
        src = src.drop_duplicates("proc_id")
        other = list(zip(src.buyer_key, src.names))
        for r in src.itertuples():
            same_b = (d.buyer_key == r.buyer_key) | (d.buyer_id.notna() & (d.buyer_id == r.buyer_id))
            done = d[same_b & d.cpv2.isin(b2s) & (d.group == "cn") & (d.pub_date > r.pub_date)]
            if any(r.names & n for n in done.names):
                continue                           # trail already closed before the cutoff
            hit = first_call(r, r.names, b2s)
            # placebo: the same buyer and rule, but a project name taken from a random other precursor
            fake = set()
            for _ in range(50):                    # a name from a different buyer's project
                bk, nm = other[rng.integers(len(other))]
                if bk != r.buyer_key and nm - r.names:
                    fake = nm - r.names
                    break
            placebo = first_call(r, fake, b2s) is not None if fake else False
            preds.append({"rule": f"{chains.CPV2.get(a2, a2)} -> {'/'.join(chains.CPV2.get(b, b) for b in sorted(b2s))}",
                          "a_cpv2": a2, "buyer": r.buyer, "buyer_key": r.buyer_key, "names": frozenset(r.names),
                          "project_name": ", ".join(sorted(r.names)), "signal_pub": r.pub_no, "signal_date": r.pub_date.date(),
                          "signal_title": r.title, "expect_from": (r.pub_date + pd.Timedelta(days=lo)).date(),
                          "expect_to": (r.pub_date + pd.Timedelta(days=hi)).date(), "hit": hit is not None, "placebo_hit": placebo,
                          "call_pub": hit.pub_no if hit is not None else None,
                          "call_date": hit.pub_date.date() if hit is not None else None,
                          "call_title": hit.title if hit is not None else None,
                          "call_cpv": hit.cpv if hit is not None else None})
    p = pd.DataFrame(preds)
    if p.empty:
        return p, rl, {}
    p = one_per_project(p)
    cd, ef, et = (pd.to_datetime(p[k]) for k in ("call_date", "expect_from", "expect_to"))
    p["in_window"] = p.hit & (cd >= ef - pd.Timedelta(days=90)) & (cd <= et + pd.Timedelta(days=90))
    p["days_after_cutoff"] = (cd - C).dt.days
    p["warning_days"] = (cd - pd.to_datetime(p.signal_date)).dt.days
    tgt = post[post.cpv2.isin({b for _, bs in plan for b in bs})]
    cov = len(set(p[p.hit].call_pub)) / len(tgt) if len(tgt) else None

    def summ(x):
        return {"n": int(len(x)), "hits": int(x.hit.sum()), "precision": round(x.hit.mean(), 3),
                "placebo": round(x.placebo_hit.mean(), 4), "in_window": int(x.in_window.sum()),
                "median_days_after_cutoff": float(x[x.hit].days_after_cutoff.median()) if x.hit.any() else None,
                "median_warning": float(x[x.hit].warning_days.median()) if x.hit.any() else None}
    s = {"mode": mode, "rules_pre_cutoff": [f"{x.a_label} -> {x.b_label}: {int(x.projects)} projects, {int(x.backward)} reverse, "
                                             f"lag {int(x.lag_p25)}-{int(x.lag_p75)} d" for x in rl.itertuples()],
         **summ(p), "target_calls": int(len(tgt)), "coverage": round(cov, 3) if cov is not None else None,
         "by_rule": {k: summ(g) for k, g in p.groupby("rule")}}
    return p, rl, s


def clock_holdout(df, C, idx):
    cn, by_id, by_name = idx
    pre = df[df.pub_date < C]
    pr = pb.estimate_end(pb.procedures(pre))
    a = pr[pr.award_date.notna() & pr.est_end.notna()]
    due_lo, due_hi = C + pd.Timedelta(days=270), pb.TODAY - pd.Timedelta(days=90)
    groups = {"due": a[(a.est_end >= due_lo) & (a.est_end <= due_hi)],
              "not_due": a[a.est_end >= pb.TODAY + pd.Timedelta(days=365)]}
    rows = []
    for gname, g in groups.items():
        for r in g.itertuples():
            c = pb.buyer_cns(r, by_id, by_name)
            hit = None
            if c is not None:
                c = c[c.proc_id != r.proc_id]
                c = pb.same_need(r.cpv4, r.cpv3, pb.tokens(r.title, r.buyer), c)
                if ((c.pub_date > r.award_date) & (c.pub_date < C)).any():
                    continue                       # already re-tendered before the cutoff
                c = c[c.pub_date >= C].sort_values("pub_date")
                hit = c.iloc[0] if len(c) else None
            rows.append({"group": gname, "award_pub": r.award_pub, "award_date": r.award_date.date(), "buyer": r.buyer,
                         "title": r.title, "cpv": r.cpv, "est_end": r.est_end.date(), "end_basis": r.end_basis, "bids": r.bids,
                         "hit": hit is not None, "call_pub": hit.pub_no if hit is not None else None,
                         "call_date": hit.pub_date.date() if hit is not None else None,
                         "call_title": hit.title if hit is not None else None})
    o = pd.DataFrame(rows)
    cd = pd.to_datetime(o.call_date)
    off = (cd - pd.to_datetime(o.est_end)).dt.days
    o["in_window"] = o.hit & (off >= -270) & (off <= 90)
    o["days_after_cutoff"] = (cd - C).dt.days
    o["warning_days"] = (cd - pd.to_datetime(o.award_date)).dt.days
    due, nd = o[o.group == "due"], o[o.group == "not_due"]
    s = {"due": int(len(due)), "due_hit": int(due.hit.sum()), "due_rate": round(due.hit.mean(), 3) if len(due) else None,
         "due_in_window": int(due.in_window.sum()), "due_in_window_rate": round(due.in_window.mean(), 3) if len(due) else None,
         "not_due": int(len(nd)), "not_due_rate": round(nd.hit.mean(), 3) if len(nd) else None,
         "lift": round(due.hit.mean() / nd.hit.mean(), 2) if len(nd) and nd.hit.mean() else None,
         "median_days_after_cutoff": float(due[due.in_window].days_after_cutoff.median()) if due.in_window.any() else None,
         "median_warning": float(due[due.in_window].warning_days.median()) if due.in_window.any() else None}
    return o, s


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    mode = "mined" if "--mined" in sys.argv else "fixed"
    C = pd.Timestamp(args[0] if args else "2025-06-01")
    cs = args[1:] or ["FIN"]
    tag = C.date().isoformat() + ("_mined" if mode == "mined" else "")
    res = {}
    for c in cs:
        df = pd.read_pickle(DATA / f"{c}_notices.pkl")
        idx = pb.build_cn_index(df)
        p, rl, s1 = chain_holdout(df, C, mode)
        o, s2 = clock_holdout(df, C, idx)
        p.assign(country=c).to_csv(OUT / f"holdout_chains_{c}_{tag}.csv", index=False)
        o.assign(country=c).to_csv(OUT / f"holdout_clock_{c}_{tag}.csv", index=False)
        res[c] = {"chains": s1, "clock": s2}
        print(c, json.dumps(res[c], ensure_ascii=False, default=str), flush=True)
    (OUT / f"holdout_{tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
