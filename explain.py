"""Print a human-readable evidence trace for a flagged tender (interpretability, no black box).

python explain.py FIN 148546-2024        # trace everything that follows from this notice
"""
import sys
import warnings
from collections import Counter

import pandas as pd

import chains
import playbooks as pb

warnings.filterwarnings("ignore")
TED = "https://ted.europa.eu/en/notice/-/detail/"


def trace(c, pub):
    df = pd.read_pickle(f"data/{c}_notices.pkl")
    titles = df[df.title.notna()].drop_duplicates(["proc_id", "group"]).title
    pb.set_rare(titles)
    n = df[df.pub_no == pub].iloc[0]
    names = pb.name_tokens(n.title, n.buyer)
    print(f"SIGNAL  {pub}  {n.pub_date.date()}  {n.buyer}")
    print(f"        \"{n.title}\"  (CPV {n.cpv}: {chains.CPV2.get(n.cpv2, n.cpv2)})  {TED}{pub}")
    if not names:
        print("        no project name found in the title -> no chain rule can fire")
        return
    for nm in names:
        print(f"        project-name word '{nm}…': used in {pb.RARE[nm]} titles nationwide, never written in lower case"
              f" mid-sentence -> treated as a proper name")
    later = df[(df.buyer_key == n.buyer_key) & (df.pub_date > n.pub_date + pd.Timedelta(days=60)) & (df.group == "cn")]
    later = later[[bool(names & pb.name_tokens(t, b)) for t, b in zip(later.title, later.buyer)]]
    for r in later.sort_values("pub_date").itertuples():
        lag = (r.pub_date - n.pub_date).days
        print(f"FOLLOW  {r.pub_no}  {r.pub_date.date()}  +{lag} days  CPV {r.cpv}: {chains.CPV2.get(r.cpv2, r.cpv2)}")
        print(f"        \"{r.title}\"  {TED}{r.pub_no}")
    if later.empty:
        print("        no follow-up call yet -> open trail on the radar")


if __name__ == "__main__":
    trace(sys.argv[1], sys.argv[2])
