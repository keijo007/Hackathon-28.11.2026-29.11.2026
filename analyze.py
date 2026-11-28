"""Run every playbook, backtest it, and write results for the demo page.

python analyze.py FIN
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import playbooks as pb
from load import load_notices

warnings.filterwarnings("ignore")
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)


def ds(x):
    return None if pd.isna(x) else pd.Timestamp(x).strftime("%Y-%m-%d")


def clean(v):
    if isinstance(v, (pd.Timestamp,)):
        return ds(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return None if np.isnan(v) else round(float(v), 2)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if v is pd.NaT:
        return None
    return v


def recs(df, cols):
    return [{c: clean(r[c]) for c in cols} for _, r in df[cols].iterrows()]


def q(s, x):
    return None if s.empty else float(np.nanquantile(s, x))


def main(countries):
    cache = Path(__file__).parent / "data" / f"{'_'.join(countries)}_notices.pkl"
    df = pd.read_pickle(cache) if cache.exists() else load_notices(countries)
    df.to_pickle(cache)
    print("notices", len(df), df.group.value_counts().to_dict())
    p = pb.estimate_end(pb.procedures(df))
    idx = pb.build_cn_index(df)
    res = {"countries": countries, "generated": ds(pb.TODAY),
           "counts": {k: int(v) for k, v in df.group.value_counts().items()}}

    # ---------------- Playbook 1: expiry clock
    awarded = p[p.award_date.notna()]
    res["end_basis"] = awarded.end_basis.fillna("unknown").value_counts().to_dict()
    eb = pb.expiry_backtest(awarded[awarded.est_end.notna()], idx)
    obs = eb[(eb.est_end >= "2024-06-01") & (eb.est_end <= pb.TODAY - pd.DateOffset(months=3))]
    # exclude multi-supplier frameworks with mini-competitions? keep, but report
    hits = obs[obs.hit]
    lo, hi = q(hits.offset_days, 0.1), q(hits.offset_days, 0.9)
    base = pb.base_rate(awarded, idx)
    # hit rate inside the learned 12-month window vs base rate in a random 12-month window
    in_win = obs.hit & obs.offset_days.between(-270, 90)
    res["expiry"] = {
        "n_contracts_ended": int(len(obs)),
        "n_retendered": int(obs.hit.sum()),
        "hit_rate": float(obs.hit.mean()) if len(obs) else None,
        "hit_rate_12m_window": float(in_win.mean()) if len(obs) else None,
        "base_rate_12m": float(base),
        "offset_median": q(hits.offset_days, 0.5), "offset_p10": lo, "offset_p90": hi,
        "warning_median": q(hits.warning_days, 0.5), "warning_p25": q(hits.warning_days, 0.25),
        "warning_p75": q(hits.warning_days, 0.75),
        "by_basis": obs.groupby(obs.end_basis.fillna("unknown")).hit.agg(["count", "mean"]).round(3).reset_index().to_dict("records"),
        "offset_hist": np.histogram(hits.offset_days.clip(-540, 270), bins=range(-540, 300, 30))[0].tolist(),
    }

    # incumbent retention: did the old winner win the replacement?
    pw = p.set_index("proc_id")[["winner_key", "winner", "bids"]]
    hh = hits[hits.new_proc.isin(pw.index) & hits.winner_key.notna()].copy()
    hh["new_winner_key"] = hh.new_proc.map(pw.winner_key)
    hh["new_winner"] = hh.new_proc.map(pw.winner)
    hh = hh[hh.new_winner_key.notna()]
    hh["kept"] = hh.winner_key == hh.new_winner_key
    hh["old_single_bid"] = hh.bids == 1
    res["incumbent"] = {
        "n_pairs": int(len(hh)),
        "kept_rate": float(hh.kept.mean()) if len(hh) else None,
        "kept_if_single_bid": float(hh[hh.old_single_bid].kept.mean()) if hh.old_single_bid.any() else None,
        "n_single_bid": int(hh.old_single_bid.sum()),
        "kept_if_competed": float(hh[hh.bids >= 2].kept.mean()) if (hh.bids >= 2).any() else None,
        "n_competed": int((hh.bids >= 2).sum()),
    }

    # proof cases: strongest, cleanly matched examples
    cases = hits.copy()
    cases["abs_off"] = cases.offset_days.abs()
    cases = cases[(cases.warning_days >= 180)].sort_values(["abs_off"]).head(400)
    cases = cases.sample(min(40, len(cases)), random_state=3).sort_values("warning_days", ascending=False)
    res["expiry_cases"] = recs(cases, ["buyer", "title", "cpv", "award_pub", "award_date", "winner", "bids",
                                       "duration_m", "end_basis", "est_end", "new_pub", "new_title", "new_date",
                                       "offset_days", "warning_days"])

    # ---------------- Live radar: contracts ending in the next 24 months, not yet re-tendered
    p_lo, p_hi = int(lo or -270), int(hi or 90)
    fut = awarded[(awarded.est_end > pb.TODAY - pd.Timedelta(days=p_lo)) &
                  (awarded.est_end <= pb.TODAY + pd.DateOffset(months=27))].copy()
    fut_bt = pb.expiry_backtest(fut, idx, window=(-30, 9))
    fut = fut.merge(fut_bt[["proc_id", "hit", "new_pub"]], on="proc_id")
    fut = fut[~fut.hit]  # already re-tendered -> not a "before it drops" lead
    fut["window_from"] = fut.est_end + pd.Timedelta(days=p_lo)
    fut["window_to"] = fut.est_end + pd.Timedelta(days=p_hi)
    fut = fut[fut.window_to > pb.TODAY]
    fut["score"] = ((fut.bids == 1) * 3 + (fut.n_mods > 0) * 2 + (fut.n_winners <= 1) * 1 +
                    np.log10(fut.value.fillna(1e4).clip(1e4, 1e9)) - 4)
    fut["why"] = fut.apply(lambda r: "; ".join(x for x in [
        f"{r.end_basis}: ends {ds(r.est_end)}",
        "won with a single bid" if r.bids == 1 else (f"{int(r.bids)} bids" if pd.notna(r.bids) else None),
        f"{r.n_mods} modification/extension notice(s)" if r.n_mods else None,
        "multi-supplier framework" if r.n_winners > 1 else None,
    ] if x), axis=1)
    radar = fut.sort_values("score", ascending=False)
    res["radar_n"] = int(len(radar))
    res["radar"] = recs(radar.head(150), ["buyer", "title", "cpv", "award_pub", "winner", "bids", "n_mods", "value",
                                         "est_end", "end_basis", "window_from", "window_to", "score", "why"])

    # ---------------- Playbook 2: building -> fit-out
    works, chain = pb.building_chain(p, idx)
    named = chain[chain.shared_name.notna()]
    res["building"] = {
        "n_projects": int(len(works)),
        "n_projects_with_fitout": int(chain.works_proc.nunique()) if len(chain) else 0,
        "n_named_links": int(named.works_proc.nunique()) if len(named) else 0,
        "lag_median": q(named.lag_days, 0.5), "lag_p25": q(named.lag_days, 0.25), "lag_p75": q(named.lag_days, 0.75),
        "kinds": named.fitout_kind.value_counts().to_dict() if len(named) else {},
    }
    nc = named.sort_values("lag_days", ascending=False).drop_duplicates("fitout_pub")
    res["building_cases"] = recs(nc.head(60), ["buyer", "works_title", "works_pub", "signal_date", "fitout_title",
                                               "fitout_pub", "fitout_kind", "fitout_date", "lag_days", "shared_name"])

    # ---------------- Playbook 3: bridge / direct award
    br = pb.bridge_backtest(df, idx)
    bo = br[br.observable]
    res["bridge"] = {
        "n_signals": int(len(bo)), "hit_rate": float(bo.hit.mean()) if len(bo) else None,
        "lag_median": q(bo[bo.hit].lag_days, 0.5),
        "by_type": bo.groupby("notice_type").hit.agg(["count", "mean"]).round(3).reset_index().to_dict("records"),
    }
    res["bridge_cases"] = recs(bo[bo.hit].sort_values("lag_days", ascending=False).head(30),
                               ["notice_type", "buyer", "title", "pub_no", "signal_date", "new_title", "new_pub", "new_date", "lag_days"])

    # ---------------- Playbook 0: PIN baseline
    pn = pb.pin_backtest(df, idx)
    po = pn[pn.observable]
    res["pin"] = {"n_signals": int(len(po)), "hit_rate": float(po.hit.mean()) if len(po) else None,
                  "lag_median": q(po[po.hit].lag_days, 0.5)}

    # ---------------- Fair comparisons: same buyer & need, 12 months after the signal vs 12 months before
    def as_sig(x):
        return x.assign(signal_date=x.pub_date)[["proc_id", "buyer", "buyer_id", "buyer_key", "cpv4", "cpv3", "title", "signal_date", "notice_type"]]
    mods = df[df.group == "mod"].drop_duplicates("proc_id")
    res["fair"] = {
        "modification": pb.before_after(as_sig(mods[mods.notice_type == "can-modif"]), idx),
        "direct_award": pb.before_after(as_sig(mods[mods.notice_type == "veat"]), idx),
        "pin": pb.before_after(as_sig(df[(df.group == "pin") & (df.notice_type == "pin-only")].assign(proc_id=lambda x: x.pub_no)), idx),
    }

    # ---------------- Event study: matching CNs per 100 contracts per 30 days, by offset from estimated end
    a = awarded[awarded.est_end.notna()]
    cnx, by_id, by_name = idx
    edges = np.arange(-720, 391, 30)
    counts, expo = np.zeros(len(edges) - 1), np.zeros(len(edges) - 1)
    for r in a.itertuples():
        lo_obs = (max(r.award_date + pd.Timedelta(days=60), pb.DATA_START) - r.est_end).days
        hi_obs = (pb.TODAY - r.est_end).days
        expo += (edges[:-1] >= lo_obs) & (edges[1:] <= hi_obs)
        c = pb.buyer_cns(r, by_id, by_name)
        if c is None:
            continue
        c = pb.same_need(r.cpv4, r.cpv3, pb.tokens(r.title, r.buyer), c[c.proc_id != r.proc_id])
        off = (c.pub_date - r.est_end).dt.days.values
        counts += np.histogram(off[(off >= lo_obs) & (off <= hi_obs)], edges)[0]
    rate = np.where(expo > 300, counts / np.maximum(expo, 1) * 100, np.nan)
    near = (edges[:-1] >= -90) & (edges[:-1] < 90)
    far = (edges[:-1] < -360) | (edges[:-1] >= 210)
    res["event_study"] = {"edges": edges[:-1].tolist(), "rate": [None if np.isnan(x) else round(float(x), 2) for x in rate],
                          "exposure": expo.astype(int).tolist(),
                          "near_rate": float(np.nanmean(rate[near])), "far_rate": float(np.nanmean(rate[far])),
                          "lift": float(np.nanmean(rate[near]) / np.nanmean(rate[far]))}

    # ---------------- Recall: how many 2026 tenders were on the expiry clock?
    rc = pb.expiry_recall(p, idx)
    rch = rc[rc.hit]
    res["recall"] = {"n_tenders_2026": int(len(rc)), "n_on_clock": int(rc.hit.sum()), "share": float(rc.hit.mean()),
                     "warning_median": q(rch.warning_days, 0.5), "warning_p25": q(rch.warning_days, 0.25),
                     "warning_p75": q(rch.warning_days, 0.75)}
    rcs = rch.assign(ty=rch.prev_title.fillna("").str.contains(r"20\d\d")).sort_values(["ty", "warning_days"], ascending=False)
    res["recall_cases"] = recs(rcs.head(80), ["pub_no", "pub_date", "buyer", "title", "cpv", "prev_award_pub", "prev_title",
                                              "prev_award_date", "prev_end", "prev_basis", "prev_winner", "prev_bids",
                                              "warning_days", "offset_days"])
    rc.to_csv(OUT / f"recall_{'_'.join(countries)}.csv", index=False)

    # ---------------- Building chain recall: project-specific fit-out tenders preceded by the building notice
    fit = cnx[cnx.cpv2.isin(["39", "32", "38", "33", "37", "42"]) & (cnx.pub_date >= "2025-01-01")]
    fit_named = fit[[bool(pb.name_tokens(t, b)) for t, b in zip(fit.title, fit.buyer)]]
    linked = set(named.fitout_pub) if len(named) else set()
    res["building"]["fitout_named_2025_26"] = int(len(fit_named))
    res["building"]["fitout_named_linked"] = int(fit_named.pub_no.isin(linked).sum())

    # ---------------- Title-year rule accuracy (against stated/duration end where both exist)
    tv = p[p.title_end_year.notna() & p.end_date.notna()]
    res["title_year"] = {"n": int(len(tv)),
                         "match_rate": float((tv.title_end_year == tv.end_date.dt.year).mean()) if len(tv) else None}

    # save
    tag = "_".join(countries)
    (OUT / f"results_{tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    eb.to_csv(OUT / f"expiry_backtest_{tag}.csv", index=False)
    chain.to_csv(OUT / f"building_chain_{tag}.csv", index=False)
    br.to_csv(OUT / f"bridge_{tag}.csv", index=False)
    radar.to_csv(OUT / f"radar_{tag}.csv", index=False)
    summary = {k: v for k, v in res.items() if not k.endswith("cases") and k != "radar"}
    print(json.dumps(summary, indent=1, default=str, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:] or ["FIN"])
