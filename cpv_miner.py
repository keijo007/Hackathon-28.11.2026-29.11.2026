"""Blind CPV-category miner (a NEGATIVE result, kept for reproducibility): no chain survives Bonferroni.
The project-name miners (chains.py, name_miner.py) replace it.

Angle miner: discover 'A is followed by B' purchase chains automatically.

For every contract notice of category A (CPV group) by a buyer, look at the same buyer's notices of
category B in the 12 months AFTER and the 12 months BEFORE. A real chain (building -> furniture) shows
up as B being much more common after A than before. Same-buyer before/after cancels out buyer size
and seasonality, and every discovered chain is a readable rule: "after A, expect B within ~N months".

python cpv_miner.py FIN
"""
import math
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

import playbooks as pb

W = 300  # window in days; < 1 year so annual cycles (and leap-year edges) cannot fake a chain
H = pd.Timedelta(days=W)


def mine(df, level=3, min_after=5, min_lift=3.0, max_buyer_cns=150):
    cn = df[df.group == "cn"].drop_duplicates("proc_id").dropna(subset=["cpv", "pub_date"]).copy()
    cn["cat"] = cn.cpv.str[:level]
    cn["bkey"] = cn.buyer_id.fillna(cn.buyer_key)
    lo, hi = pb.DATA_START + H, pb.TODAY - H
    n_a = defaultdict(int)
    after = defaultdict(int)
    before = defaultdict(int)
    examples = defaultdict(list)
    lags = defaultdict(list)
    base_after = defaultdict(int)
    base_before = defaultdict(int)
    for _, g in cn.groupby("bkey"):
        # central purchasing bodies buy for many organisations: 'same buyer' means little there
        if len(g) < 2 or len(g) > max_buyer_cns:
            continue
        d = g.pub_date.values
        cats = g.cat.values
        titles = g.title.values
        pubs = g.pub_no.values
        for i in np.where((d >= np.datetime64(lo)) & (d <= np.datetime64(hi)))[0]:
            a = cats[i]
            n_a[a] += 1
            dt = (d - d[i]) / np.timedelta64(1, "D")
            aft = (dt > 0) & (dt <= W)
            bef = (dt < 0) & (dt >= -W)
            if not aft.any() or not bef.any():
                continue  # buyer must be active on both sides, or growth/decline fakes a chain
            for b in set(cats[aft]):
                base_after[b] += 1
            for b in set(cats[bef]):
                base_before[b] += 1
            seen = set()
            for j in np.where(aft)[0]:
                b = cats[j]
                if b == a or b in seen:
                    continue
                seen.add(b)
                after[(a, b)] += 1
                lags[(a, b)].append(dt[j])
                if len(examples[(a, b)]) < 5:
                    examples[(a, b)].append((pubs[i], titles[i], str(d[i])[:10], pubs[j], titles[j], str(d[j])[:10]))
            for b in set(cats[bef]) - {a}:
                before[(a, b)] += 1
    rows = []
    for k, n in after.items():
        a, b = k
        if n < min_after:
            continue
        raw = (n + 1) / (before[k] + 1)
        trend = (base_after[b] + 1) / (base_before[b] + 1)  # how much B grows after ANY notice
        lift = raw / trend
        if lift < min_lift:
            continue
        # one-sided binomial test: is 'after' too large given after+before and B's general trend?
        m, p0 = n + before[k], trend / (1 + trend)
        pval = sum(math.comb(m, x) * p0 ** x * (1 - p0) ** (m - x) for x in range(n, m + 1))
        rows.append({"A": a, "B": b, "n_A": n_a[a], "after": n, "before": before[k],
                     "p_after": n / n_a[a], "lift": lift, "trend_B": trend, "lag_median": float(np.median(lags[k])), "p": pval,
                     "examples": examples[k]})
    out = pd.DataFrame(rows)
    if len(out):
        n_tests = sum(1 for v in after.values() if v >= min_after)
        out["p_bonf"] = (out.p * n_tests).clip(upper=1)
        out["score"] = np.log(out.lift) * np.sqrt(out.after)
        out = out.sort_values("p")
    return out


if __name__ == "__main__":
    countries = sys.argv[1:] or ["FIN"]
    df = pd.read_pickle(f"data/{'_'.join(countries)}_notices.pkl")
    res = mine(df)
    res.to_pickle(f"out/chains_{'_'.join(countries)}.pkl")
    pd.set_option("display.width", 250)
    print(len(res), "chains;", int((res.p_bonf < 0.05).sum()), "significant after Bonferroni")
    for r in res.head(30).itertuples():
        ex = r.examples[0]
        print(f"{r.A}→{r.B}  after={r.after:3d} before={r.before:3d} of {r.n_A:4d}  lift x{r.lift:4.1f}  lag~{r.lag_median:.0f}d p={r.p_bonf:.3f} | "
              f"{ex[1][:45]!s} ({ex[2]}) ==> {ex[4][:45]!s} ({ex[5]})")
