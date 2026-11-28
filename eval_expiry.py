"""Honest evaluation of the expiry clock.

Event study: for every awarded contract with an estimated end date, take ALL later contract notices
from the same buyer for the same need, and measure their offset from the contract's end date.
Divide by exposure (how many contracts could have shown a CN at that offset, given our data window).
If contract ends drive re-tendering, the rate peaks shortly before the end date; if matches are
coincidence, the rate is flat.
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
cn_tok = cn.set_index("proc_id").tok

DATA_END = pb.TODAY
BIN = 30
EDGES = np.arange(-720, 391, BIN)


def matches(r, mode):
    c = pb.buyer_cns(r, by_id, by_name)
    if c is None:
        return c
    c = c[(c.proc_id != r.proc_id) & (c.pub_date > r.award_date + pd.Timedelta(days=60))]
    t = pb.tokens(r.title)
    sim = c.tok.map(lambda x: pb.jaccard(t, x))
    if mode == "loose":   # current rule
        ok = (c.cpv4 == r.cpv4) | ((c.cpv3 == r.cpv3) & (sim >= 0.25)) | (sim >= 0.5)
    elif mode == "strict":  # same CPV class AND overlapping title words, or near-identical title
        ok = ((c.cpv4 == r.cpv4) & (sim >= 0.2)) | (sim >= 0.5)
    else:  # exact: same 8-digit CPV and title overlap, or near-identical title
        ok = ((c.cpv == r.cpv) & (sim >= 0.2)) | (sim >= 0.5)
    return c[ok]


for mode in ["loose", "strict", "exact"]:
    counts = np.zeros(len(EDGES) - 1)
    expo = np.zeros(len(EDGES) - 1)
    first_hit = []
    for r in a.itertuples():
        lo_obs = (max(r.award_date + pd.Timedelta(days=60), pb.DATA_START) - r.est_end).days
        hi_obs = (DATA_END - r.est_end).days
        expo += (EDGES[:-1] >= lo_obs) & (EDGES[1:] <= hi_obs)
        c = matches(r, mode)
        if c is None or c.empty:
            continue
        off = (c.pub_date - r.est_end).dt.days.values
        off = off[(off >= lo_obs) & (off <= hi_obs)]
        h, _ = np.histogram(off, EDGES)
        counts += h
    rate = np.where(expo > 50, counts / np.maximum(expo, 1), np.nan) * 100  # matching CNs per 100 contracts per 30 days
    print(f"\n== {mode}: matching CNs per 100 contracts per 30-day bin (offset from estimated end) ==")
    for e, rt, x in zip(EDGES[:-1], rate, expo):
        if not np.isnan(rt):
            print(f"{e:+5d}d  {rt:5.2f}  {'#' * int(rt * 4)}  (n={int(x)})")
    win = (EDGES[:-1] >= -270) & (EDGES[:-1] < 90)
    far = ((EDGES[:-1] < -450) | (EDGES[:-1] >= 210)) & ~np.isnan(rate)
    print(f"mean rate in [-270,+90]: {np.nanmean(rate[win]):.2f}   far from end: {np.nanmean(rate[far]):.2f}   lift x{np.nanmean(rate[win]) / np.nanmean(rate[far]):.1f}")
