"""Paired comparison per segment: P(strict-matching CN in the 'expiry window') vs P(in an equal-length placebo window).

Window  = [end - 270d, end + 90d]   (12 months around the end, where we predict the re-tender)
Placebo = [end - 720d, end - 360d]  (12 months, well before the end)
Only contracts where BOTH windows are fully inside the observable period count, so the comparison is fair.
"""
import sys
import warnings

import numpy as np
import pandas as pd

import playbooks as pb

warnings.filterwarnings("ignore")
countries = sys.argv[1:] or ["FIN"]
df = pd.read_pickle(f"data/{'_'.join(countries)}_notices.pkl")
p = pb.estimate_end(pb.procedures(df))
a = p[p.award_date.notna() & p.est_end.notna()].copy()
cn, by_id, by_name = pb.build_cn_index(df)

RECURRING = {
    "909": "cleaning", "555": "catering", "601": "transport", "602": "transport", "604": "transport",
    "725": "IT operations", "722": "software services", "480": "software", "481": "software", "482": "software",
    "483": "software", "484": "software", "485": "software", "486": "software", "487": "software", "488": "software",
    "150": "food", "151": "food", "152": "food", "153": "food", "155": "food", "158": "food", "159": "food",
    "093": "energy", "091": "energy", "905": "waste", "797": "security", "665": "insurance", "331": "medical supplies",
    "336": "pharma", "337": "medical supplies", "338": "medical supplies", "301": "office supplies", "302": "IT hardware",
    "501": "vehicle maintenance", "507": "building maintenance", "508": "maintenance", "853": "social services",
    "851": "health services", "804": "training", "799": "business services", "641": "postal", "642": "telecom",
    "771": "grounds", "906": "street cleaning", "349": "vehicles", "091": "fuel", "301": "office",
}
a["recurring"] = a.cpv3.isin(RECURRING)
a["is_fw"] = a.framework.isin(["fa-w-rc", "fa-wo-rc", "fa-mix"])

W, PL = (-270, 90), (-720, -360)
rows = []
for r in a.itertuples():
    lo_obs = max(r.award_date + pd.Timedelta(days=60), pb.DATA_START)
    if r.est_end + pd.Timedelta(days=PL[0]) < lo_obs or r.est_end + pd.Timedelta(days=W[1]) > pb.TODAY:
        continue
    c = pb.buyer_cns(r, by_id, by_name)
    inw = inp = False
    if c is not None:
        c = c[(c.proc_id != r.proc_id)]
        t = pb.tokens(r.title)
        sim = c.tok.map(lambda x: pb.jaccard(t, x))
        c = c[((c.cpv4 == r.cpv4) & (sim >= 0.2)) | (sim >= 0.5)]
        off = (c.pub_date - r.est_end).dt.days
        inw = off.between(*W).any()
        inp = off.between(*PL).any()
    rows.append({"recurring": r.recurring, "is_fw": r.is_fw, "basis": r.end_basis, "inw": inw, "inp": inp,
                 "dur": r.duration_m, "single_buyer_size": None})
e = pd.DataFrame(rows)
print("paired contracts:", len(e))


def show(name, s):
    if len(s) < 20:
        return
    print(f"{name:38s} n={len(s):5d}  window={s.inw.mean():.1%}  placebo={s.inp.mean():.1%}  lift x{s.inw.mean() / max(s.inp.mean(), 1e-9):.1f}")


show("all", e)
for k, g in e.groupby("recurring"):
    show(f"recurring={k}", g)
for k, g in e.groupby("is_fw"):
    show(f"framework={k}", g)
for k, g in e.groupby("basis"):
    show(f"basis={k}", g)
show("recurring & framework", e[e.recurring & e.is_fw])
show("recurring & start+duration", e[e.recurring & (e.basis == "start + duration")])
