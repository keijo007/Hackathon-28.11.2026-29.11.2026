"""Signal on TED, outcome on the national portal: link TED construction/design notices (CPV 45/71) to later
national fit-out calls (furniture, AV, kitchen, lab, medical, sports) in Viran's dataset that name the same project
and come from a buyer with an overlapping name."""
import warnings
import duckdb
import numpy as np
import pandas as pd
import playbooks as pb

warnings.filterwarnings("ignore")
import os
import sys

# Viran's dataset (huggingface.co/datasets/viran-ai/win-before-the-tender-drops, gated: accept its terms first):
#   hf download viran-ai/win-before-the-tender-drops --repo-type dataset --local-dir data/viran-hf
P = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("VIRAN_NOTICES", "data/viran-hf/data/notices.parquet")
if not os.path.exists(P):
    P = "../tender-radar/data/viran-hf/data/notices.parquet"
CMAP = {"FI": "FIN", "SE": "SWE", "NO": "NOR", "DK": "DNK", "EE": "EST"}


def btok(s):
    return {w.lower()[:6] for w in pb.WORD.findall(s or "") if len(w) >= 4}


nat = duckdb.sql(f"""select notice_ref, notice_type, published_at, source, country, title, buyer_name, cpv_codes, url
  from '{P}' where source<>'ted' and country in ('FI','SE','NO','DK','EE') and notice_type in ('competition','prior_info')""").df()
nat["cpv2"] = nat.cpv_codes.map(lambda c: c[0][:2] if c is not None and len(c) else None)
nat["date"] = pd.to_datetime(nat.published_at, utc=True).dt.tz_localize(None)
fit = nat[nat.cpv2.isin(["39", "32", "38", "33", "37", "42"])]
print("national calls", len(nat), "fit-out", len(fit), fit.source.value_counts().to_dict())
out = []
for cc, g in fit.groupby("country"):
    df = pd.read_pickle(f"data/{CMAP[cc]}_notices.pkl")
    pb.set_rare(pd.concat([df[df.title.notna()].drop_duplicates(["proc_id", "group"]).title, nat[nat.country == cc].title]))
    pre = df[df.cpv2.isin(["45", "71"]) & df.title.notna()].drop_duplicates("proc_id")
    pre = pre.assign(names=[pb.name_tokens(t, b) for t, b in zip(pre.title, pre.buyer)], btok=pre.buyer.map(btok))
    pre = pre[pre.names.map(len) > 0]
    for r in g.itertuples():
        nm = pb.name_tokens(r.title, r.buyer_name)
        if not nm:
            continue
        bt = btok(r.buyer_name)
        m = np.array([bool(nm & x) and bool(bt & y) for x, y in zip(pre.names, pre.btok)], dtype=bool)
        c = pre[m]
        c = c[c.pub_date < r.date - pd.Timedelta(days=30)]
        if len(c):
            s = c.sort_values("pub_date").iloc[0]
            out.append({"country": cc, "signal_pub": s.pub_no, "signal_date": s.pub_date.date(), "signal_cpv": s.cpv,
                        "signal_title": s.title, "buyer": s.buyer, "nat_source": r.source, "nat_ref": r.notice_ref,
                        "nat_date": r.date.date(), "nat_cpv": r.cpv_codes[0], "nat_title": r.title, "url": r.url,
                        "lag_days": (r.date - s.pub_date).days, "name": ", ".join(sorted(nm & s.names))})
o = pd.DataFrame(out)
o.to_csv("out/ted_to_national.csv", index=False)
print("linked national fit-out calls:", len(o))
for x in o.sort_values("lag_days", ascending=False).itertuples():
    print(f"{x.country} TED {x.signal_pub} {x.signal_date} [{x.signal_cpv[:2]}] {x.signal_title[:50]} -> {x.nat_source} {x.nat_date} "
          f"({x.lag_days}d) [{x.nat_cpv[:2]}] {x.nat_title[:55]} [{x.name}]")
