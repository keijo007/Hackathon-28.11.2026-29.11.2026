"""Playbook 5: will the incumbent win again?

A tender we see coming is only worth chasing if an outsider has a real chance. For every award we look
back for the same buyer's previous award of the same need (same CPV class + overlapping title words,
the matcher used by the contract clock). Then we ask: did the previous winner win again?

The signals we cannot see (relationships, how happy the buyer is) are replaced by public stand-ins,
each computed ONLY from awards published before the tender being scored:
  - how many bids this buyer's tenders in this CPV division usually get
  - how often this buyer has switched supplier before
  - whether the previous round got a single bid
  - contract size, framework / several winners, CPV division, country

Two outputs:
  1. a readable table: re-win rate per bucket (rules, no black box)
  2. a small logistic regression with a time split (fit on older pairs, scored on the newest),
     reported with AUC and calibration, then applied to contracts due in the next 18 months.

python win_odds.py FIN SWE DNK NOR EST
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import playbooks as pb

warnings.filterwarnings("ignore")
HERE = Path(__file__).parent
OUT, DATA = HERE / "out", HERE / "data"
SPLIT = pd.Timestamp("2025-12-01")      # fit on pairs whose new award came before this, score after
MAX_GAP_D = 365 * 6
MIN_GAP_D = 180       # a re-tender, not a sibling lot or a mini-competition a few weeks later
MIN_SIM = 0.5         # near-identical need (sibling lots like "kohde 2" / "kohde 15" score lower)
FIRM_GENERIC = {"suomen", "helsingin", "finland", "sverige", "danmark", "norge", "eesti", "group", "ryhmittymä",
                "konsortio", "insinööritoimisto", "rakennus", "kuljetus", "liikenne", "taksi", "nordic", "scandinavia"}


def notices(c):
    return pd.read_pickle(DATA / f"{c}_notices.pkl")


def same_firm(a, b):
    """Normalised winner names; also accept one name containing the other ('lassila tikanoja' ~ 'lassila tikanoja oyj')."""
    if not a or not b:
        return False
    if a == b or (min(len(a), len(b)) >= 6 and (a in b or b in a)):
        return True
    fa, fb = a.split()[0], b.split()[0]   # same group: 'gofore verify' ~ 'gofore finland'
    return fa == fb and len(fa) >= 5 and fa not in FIRM_GENERIC


def awards(df):
    p = pb.procedures(df)
    a = p[p.winner_key.notna() & p.award_date.notna()].copy()
    a["tok"] = [pb.tokens(t, b) for t, b in zip(a.title, a.buyer)]
    a["bkey"] = a.buyer_id.fillna(a.buyer_key)
    return a.sort_values("award_date").reset_index(drop=True)


def pairs(a):
    """Each award -> the same buyer's most recent earlier award of the same need."""
    rows = []
    for _, g in a.groupby("bkey"):
        if len(g) < 2:
            continue
        g = g.reset_index(drop=True)
        for i in range(1, len(g)):
            cur = g.iloc[i]
            prev = g.iloc[:i]
            prev = prev[(cur.award_date - prev.award_date).dt.days.between(MIN_GAP_D, MAX_GAP_D)]
            if prev.empty:
                continue
            m = pb.same_need(cur.cpv4, cur.cpv3, cur.tok, prev)
            m = m[m.sim >= MIN_SIM]
            if m.empty:
                continue
            pr = m.sort_values(["award_date", "sim"]).iloc[-1]
            rows.append({
                "buyer": cur.buyer, "bkey": cur.bkey, "cpv2": cur.cpv2,
                "prev_proc": pr.proc_id, "prev_award": pr.award_date, "prev_title": pr.title,
                "prev_winner": pr.winner, "prev_bids": pr.bids, "prev_multi": pr.n_winners > 1,
                "proc": cur.proc_id, "award": cur.award_date, "title": cur.title, "winner": cur.winner,
                "bids": cur.bids, "multi": cur.n_winners > 1, "value": cur.value, "framework": cur.framework,
                "sim": round(float(pr.sim), 2),
                "rewin": same_firm(pr.winner_key, cur.winner_key),
            })
    return pd.DataFrame(rows)


def history_features(pp, a):
    """Stand-ins computed only from what was public before the new award (no look-ahead)."""
    pp = pp.sort_values("award").reset_index(drop=True)
    bid_hist = a[a.bids.notna()][["bkey", "cpv2", "award_date", "bids"]]
    med_bids, switch_rate, n_prior = [], [], []
    for r in pp.itertuples():
        h = bid_hist[(bid_hist.bkey == r.bkey) & (bid_hist.cpv2 == r.cpv2) & (bid_hist.award_date < r.award)]
        med_bids.append(h.bids.median() if len(h) else np.nan)
        prior = pp[(pp.bkey == r.bkey) & (pp.award < r.award)]
        n_prior.append(len(prior))
        switch_rate.append(prior.rewin.mean() if len(prior) else np.nan)
    pp["buyer_med_bids"] = med_bids
    pp["buyer_rewin_rate"] = switch_rate
    pp["buyer_prior_pairs"] = n_prior
    return pp


FEATS = ["prev_single_bid", "few_bids", "many_bids", "bids_unknown", "buyer_rewin_rate", "no_history", "multi_winner", "framework", "log_value", "value_unknown"]


def design(pp):
    X = pd.DataFrame(index=pp.index)
    mb = pp.buyer_med_bids
    X["prev_single_bid"] = (pp.prev_bids == 1).astype(float)
    X["few_bids"] = (mb <= 2).astype(float)
    X["many_bids"] = (mb >= 5).astype(float)
    X["bids_unknown"] = mb.isna().astype(float)
    X["buyer_rewin_rate"] = pp.buyer_rewin_rate.fillna(0)
    X["no_history"] = pp.buyer_rewin_rate.isna().astype(float)
    X["multi_winner"] = (pp.prev_multi | pp.multi).astype(float)
    X["framework"] = pp.framework.astype(str).str.lower().isin(["true", "fa-wo-rc", "fa-w-rc", "fa-mix"]).astype(float)
    v = pd.to_numeric(pp.value, errors="coerce")
    X["log_value"] = np.log10(v.where(v > 1000)).fillna(0)
    X["value_unknown"] = (v.isna() | (v <= 1000)).astype(float)
    return X[FEATS]


def fit_logit(X, y, l2=1.0, iters=500):
    """Plain L2 logistic regression by Newton steps (numpy only, so the repo keeps its two dependencies)."""
    Xb = np.c_[np.ones(len(X)), X.values]
    w = np.zeros(Xb.shape[1])
    R = np.eye(len(w)) * l2
    R[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Xb @ w))
        g = Xb.T @ (p - y) + R @ w
        H = (Xb * (p * (1 - p))[:, None]).T @ Xb + R
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def predict(w, X):
    return 1 / (1 + np.exp(-(np.c_[np.ones(len(X)), X.values] @ w)))


def auc(y, s):
    y, s = np.asarray(y), np.asarray(s)
    pos, neg = s[y == 1], s[y == 0]
    if not len(pos) or not len(neg):
        return None
    r = pd.Series(np.r_[pos, neg]).rank().values
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def buckets(pp):
    """The readable version: re-win rate per stand-in, no model needed."""
    out = []

    def add(name, m):
        s = pp[m]
        if len(s) >= 30:
            out.append({"bucket": name, "pairs": int(len(s)), "rewin_rate": round(float(s.rewin.mean()), 3)})

    add("all pairs", pp.index == pp.index)
    add("one winner both rounds", ~pp.prev_multi & ~pp.multi)
    add("several winners (framework)", pp.prev_multi | pp.multi)
    add("previous round: single bid", pp.prev_bids == 1)
    add("previous round: 2-4 bids", pp.prev_bids.between(2, 4))
    add("previous round: 5+ bids", pp.prev_bids >= 5)
    add("buyer usually gets <=2 bids", pp.buyer_med_bids <= 2)
    add("buyer usually gets 5+ bids", pp.buyer_med_bids >= 5)
    add("buyer's earlier rounds: incumbent always lost", pp.buyer_rewin_rate == 0)
    add("buyer's earlier rounds: incumbent won at least half", pp.buyer_rewin_rate >= .5)
    add("first round we see for this buyer", pp.buyer_rewin_rate.isna())
    for c2, s in pp.groupby("cpv2"):
        if len(s) >= 80:
            add(f"CPV {c2}", pp.cpv2 == c2)
    return out


def due_contracts(a, w, pp_all, country):
    """Contracts whose estimated end falls in the next 18 months: who holds them, and P(they keep them)."""
    p = pb.estimate_end(a)
    today = pb.TODAY
    d = p[p.est_end.between(today, today + pd.DateOffset(months=18))].copy()
    if d.empty:
        return d
    bid_hist = a[a.bids.notna()]
    rows = []
    for r in d.itertuples():
        h = bid_hist[(bid_hist.bkey == r.bkey) & (bid_hist.cpv2 == r.cpv2)]
        prior = pp_all[pp_all.bkey == r.bkey]
        rows.append({"buyer_med_bids": h.bids.median() if len(h) else np.nan,
                     "buyer_rewin_rate": prior.rewin.mean() if len(prior) else np.nan,
                     "prev_bids": r.bids, "prev_multi": r.n_winners > 1, "multi": False,
                     "framework": r.framework, "value": r.value})
    f = pd.DataFrame(rows, index=d.index)
    d["p_incumbent_keeps"] = predict(w, design(f)).round(3)
    d["p_challenger"] = (1 - d.p_incumbent_keeps).round(3)
    d["country"] = country
    return d[["country", "buyer", "title", "cpv", "winner", "award_pub", "est_end", "end_basis", "bids",
              "value", "p_incumbent_keeps", "p_challenger"]].sort_values("p_challenger", ascending=False)


def main(cs):
    allp, aw = [], {}
    for c in cs:
        a = awards(notices(c))
        pp = history_features(pairs(a), a)
        pp["country"] = c
        aw[c] = a
        allp.append(pp)
        print(c, "awards", len(a), "pairs", len(pp), "rewin", round(pp.rewin.mean(), 3), flush=True)
    pp = pd.concat(allp, ignore_index=True)
    X = design(pp)
    for c in cs:
        X[f"c_{c}"] = (pp.country == c).astype(float)
    X = X.drop(columns=[f"c_{cs[0]}"]) if len(cs) > 1 else X
    y = pp.rewin.astype(float).values
    tr, te = (pp.award < SPLIT).values, (pp.award >= SPLIT).values
    w = fit_logit(X[tr], y[tr])
    s = predict(w, X[te])
    cal = pd.DataFrame({"p": s, "y": y[te]}).assign(bin=lambda d: pd.cut(d.p, [0, .2, .4, .6, .8, 1]))
    cal = cal.groupby("bin", observed=True).agg(n=("y", "size"), predicted=("p", "mean"), actual=("y", "mean")).round(3)
    res = {
        "countries": cs, "split": str(SPLIT.date()),
        "pairs": int(len(pp)), "train": int(tr.sum()), "test": int(te.sum()),
        "rewin_rate_all": round(float(y.mean()), 3),
        "rewin_by_country": {c: round(float(g.rewin.mean()), 3) for c, g in pp.groupby("country")},
        "test_auc": round(auc(y[te], s), 3) if te.sum() else None,
        "test_auc_baseline_country_only": None,
        "coefficients": {k: round(float(v), 3) for k, v in zip(["intercept"] + list(X.columns), w)},
        "calibration_test": cal.reset_index().astype({"bin": str}).to_dict("records"),
        "buckets": buckets(pp),
    }
    cc = [k for k in X.columns if k.startswith("c_")]
    if cc:
        w0 = fit_logit(X.loc[tr, cc], y[tr])
        res["test_auc_baseline_country_only"] = round(auc(y[te], predict(w0, X.loc[te, cc])), 3)
    tag = "_".join(cs)
    pp.drop(columns=["bkey"]).to_csv(OUT / f"win_pairs_{tag}.csv", index=False)
    # refit on everything for the forward-looking list
    wf = fit_logit(X, y)
    due = []
    for c in cs:
        Xc_cols = [k for k in X.columns if not k.startswith("c_")]
        wc = np.r_[wf[0] + (wf[1 + list(X.columns).index(f"c_{c}")] if f"c_{c}" in X.columns else 0),
                   [wf[1 + list(X.columns).index(k)] for k in Xc_cols]]
        due.append(due_contracts(aw[c], wc, pp[pp.country == c], c))
    due = pd.concat(due, ignore_index=True)
    due.to_csv(OUT / f"win_odds_due_{tag}.csv", index=False)
    res["due_18m"] = int(len(due))
    res["due_18m_challenger_ge_50pct"] = int((due.p_challenger >= .5).sum())
    (OUT / f"win_odds_{tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "buckets"}, ensure_ascii=False, indent=1, default=str))
    print(pd.DataFrame(res["buckets"]).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1:] or ["FIN"])
