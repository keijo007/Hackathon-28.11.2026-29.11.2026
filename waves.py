"""Negative test: do buyers imitate each other? (peer waves)

Adoption = a buyer's first call in a CPV class (5 digits) after at least 12 months without one.
For every country, class and month m we count W = adoptions by other buyers in the 3 months before m
and Y = adoptions in the 6 months from m. If buyers imitated each other, Y would rise with W above the
class's normal level. Placebo: each adoption's month is shuffled within the observable window.

python waves.py FIN SWE DNK NOR EST
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).parent
K = 5
START = pd.Period("2023-11", "M") + 12          # first month with a full 12-month look-back
E0, E1 = pd.Period("2025-02", "M"), pd.Period("2026-05", "M")   # months scored (W and Y both observable)
LAST = pd.Period("2026-10", "M")

def adoptions(countries):
    rows = []
    for c in countries:
        d = pd.read_pickle(HERE / "data" / f"{c}_notices.pkl")
        d = d[d.group == "cn"].drop_duplicates("proc_id")
        d = d[d.cpv.astype(str).str.len() >= 8]
        d = d.assign(cls=d.cpv.astype(str).str[:K], m=d.pub_date.dt.to_period("M"), country=c)
        rows.append(d[["country", "buyer_key", "cls", "m", "pub_date"]])
    d = pd.concat(rows)
    d = d[d.cls.str[-1] != "0"].sort_values("pub_date")          # specific classes only
    prev = d.groupby(["country", "buyer_key", "cls"]).pub_date.shift()
    d = d[(prev.isna() | ((d.pub_date - prev).dt.days > 365)) & (d.m >= START)]
    return d.drop_duplicates(["country", "buyer_key", "cls", "m"])

def lift_table(a):
    cnt = a.groupby(["country", "cls", "m"]).size()
    keys = a.groupby(["country", "cls"]).size()
    recs, span = [], pd.period_range(START, LAST, freq="M")
    for co, cl in keys[keys >= 6].index:
        s = cnt.loc[(co, cl)].reindex(span, fill_value=0)
        for m in pd.period_range(E0, E1, freq="M"):
            recs.append((co, cl, s.loc[m - 3:m - 1].sum(), s.loc[m:m + 5].sum()))
    t = pd.DataFrame(recs, columns=["country", "cls", "W", "Y"])
    t["Ybar"] = t.groupby(["country", "cls"]).Y.transform("mean")
    t["W_bucket"] = pd.cut(t.W, [-1, 0, 1, 2, 4, 10**6], labels=["0", "1", "2", "3-4", "5+"])
    g = t.groupby("W_bucket", observed=True).agg(cells=("Y", "size"), Y=("Y", "sum"), Ybar=("Ybar", "sum"))
    return (g.Y / g.Ybar).round(2), len(keys[keys >= 6])

if __name__ == "__main__":
    countries = sys.argv[1:] or ["FIN", "SWE", "DNK", "NOR", "EST"]
    a = adoptions(countries)
    real, n_cls = lift_table(a)
    rng, span = np.random.default_rng(0), pd.period_range(START, LAST, freq="M")
    plac = []
    for _ in range(10):
        b = a.copy(); b["m"] = rng.choice(span, len(b)); plac.append(lift_table(b)[0])
    plac = pd.concat(plac, axis=1).mean(axis=1).round(2)
    res = {"adoptions": int(len(a)), "classes": int(n_cls),
           "lift_next_6m_by_peer_adoptions_last_3m": real.to_dict(), "placebo_lift": plac.to_dict()}
    print(json.dumps(res, indent=1))
    (HERE / "out" / f"waves_{'_'.join(countries)}.json").write_text(json.dumps(res, indent=1))
