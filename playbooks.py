"""Tender Radar playbooks: explicit, traceable rules that flag a tender before it is published.

Each playbook turns public notices into SIGNALS (signal date + why) and is backtested:
did a matching contract notice (CN) appear later, and how many days of warning did we get?
"""
import re

import numpy as np
import pandas as pd

from load import load_notices

TODAY = pd.Timestamp("2026-11-28")
DATA_START = pd.Timestamp("2023-11-01")


# --------------------------------------------------------------------------- tables

def procedures(df):
    """One row per procedure: merge its CN, CAN and modification notices."""
    d = df[df.proc_id.notna() & df.group.isin(["cn", "can", "mod"])].copy()
    # descriptive fields come from the CN when there is one (rank 0), else the earliest notice
    d["rank"] = d.group.map({"cn": 0, "can": 1, "mod": 2})
    d = d.sort_values(["rank", "pub_date"])
    p = d.groupby("proc_id").agg(
        buyer=("buyer", "first"), buyer_key=("buyer_key", "first"), buyer_id=("buyer_id", "first"),
        cpv=("cpv", "first"), title=("title", "first"), framework=("framework", "first"),
        title_end_year=("title_end_year", "first"), notice_type=("notice_type", "first"),
        duration_m=("duration_m", "max"), start_date=("start_date", "min"), end_date=("end_date", "max"),
        conclusion_date=("conclusion_date", "min"), est_value=("est_value", "max"),
    )
    cn = d[d.group == "cn"].sort_values("pub_date").groupby("proc_id").agg(
        cn_date=("pub_date", "min"), cn_pub=("pub_no", "first"))
    can = d[d.group == "can"].sort_values("pub_date").groupby("proc_id").agg(
        award_date=("pub_date", "min"), award_pub=("pub_no", "first"), winner=("winner", "first"),
        winner_key=("winner_key", "first"), n_winners=("n_winners", "max"), bids=("bids", "min"),
        tender_value=("tender_value", "max"), lot_status=("lot_status", lambda s: ",".join(sorted(set(",".join(s.dropna()).split(",")) - {""})) or None))
    mods = d[d.group == "mod"].groupby("proc_id").size().rename("n_mods")
    p = p.join(cn).join(can).join(mods)
    p["n_mods"] = p.n_mods.fillna(0).astype(int)
    p["n_winners"] = p.n_winners.fillna(0)
    p["value"] = p.tender_value.fillna(p.est_value)
    p = p.reset_index()
    for c in ("cpv",):
        p[c + "2"], p[c + "3"], p[c + "4"] = p[c].str[:2], p[c].str[:3], p[c].str[:4]
    return p


def estimate_end(p):
    """Rule-based contract end. Records which rule fired (end_basis) for traceability."""
    start = p.start_date.fillna(p.conclusion_date).fillna(p.award_date)
    by_dur = start + pd.to_timedelta(p.duration_m * 30.44, unit="D")
    by_title = pd.to_datetime(p.title_end_year.astype("Int64").astype(str) + "-12-31", format="%Y-%m-%d", errors="coerce")
    end = p.end_date.copy()
    basis = pd.Series(np.where(end.notna(), "stated end date", None), index=p.index, dtype=object)
    m = end.isna() & by_dur.notna()
    end[m], basis[m] = by_dur[m], "start + duration"
    m = end.isna() & by_title.notna()
    end[m], basis[m] = by_title[m], "years in title"
    p = p.copy()
    bad = (end > "2040-12-31") | (end < "2020-01-01")
    end[bad], basis[bad] = pd.NaT, None
    p["est_end"], p["end_basis"] = end, basis
    return p


# --------------------------------------------------------------------------- matching

TOK = re.compile(r"[a-zåäöæøõü0-9]{4,}")
GENERIC = set("""hankinta hankinnat palvelut palvelu palveluiden palvelujen tarjouspyyntö puitejärjestelyn
puitejärjestely hankintasopimus sopimus urakka kunta kaupunki kaupungin vuosille vuosina
optio optiovuosi optiovuodet services service supply procurement framework agreement contract""".split())


def tokens(t, buyer=None):
    """Title words, cut to a 7-letter stem so Finnish inflections match (koulukuljetukset ~ koulukuljetuksia).
    Words from the buyer's own name are dropped: they say who buys, not what."""
    drop = {w[:7] for w in TOK.findall((buyer or "").lower())}
    return {w[:7] for w in TOK.findall((t or "").lower())
            if w not in GENERIC and not w.isdigit() and w[:7] not in drop}


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def same_buyer(a, b):
    return (a.buyer_id is not None and a.buyer_id == b.buyer_id) or (a.buyer_key and a.buyer_key == b.buyer_key)


def build_cn_index(df):
    """Index of contract notices (the 'tender drops' events) by buyer."""
    cn = df[df.group == "cn"].drop_duplicates("proc_id").copy()
    cn["tok"] = [tokens(t, b) for t, b in zip(cn.title, cn.buyer)]
    by_id = {k: g for k, g in cn.groupby("buyer_id")}
    by_name = {k: g for k, g in cn.groupby("buyer_key")}
    return cn, by_id, by_name


def buyer_cns(row, by_id, by_name):
    parts = []
    if row.buyer_id in by_id:
        parts.append(by_id[row.buyer_id])
    if row.buyer_key in by_name:
        parts.append(by_name[row.buyer_key])
    if not parts:
        return None
    return pd.concat(parts).drop_duplicates("proc_id")


def same_need(row_cpv4, row_cpv3, row_tok, cands):
    """Same need = same CPV class AND overlapping title words, or near-identical title."""
    sim = cands.tok.map(lambda t: jaccard(row_tok, t))
    ok = ((cands.cpv4 == row_cpv4) & (sim >= 0.2)) | (sim >= 0.5)
    return cands[ok].assign(sim=sim[ok])


# --------------------------------------------------------------------------- playbook 1: expiry clock

def expiry_backtest(p, idx, window=(-18, 9)):
    """For awarded contracts whose estimated end already passed, find the replacement CN."""
    cn, by_id, by_name = idx
    lo, hi = window
    rows = []
    for r in p.itertuples():
        if pd.isna(r.est_end) or pd.isna(r.award_date):
            continue
        cands = buyer_cns(r, by_id, by_name)
        hit = None
        if cands is not None:
            cands = cands[(cands.proc_id != r.proc_id) & (cands.pub_date > r.award_date + pd.Timedelta(days=60))]
            cands = same_need(r.cpv4, r.cpv3, tokens(r.title, r.buyer), cands)
            cands = cands[(cands.pub_date >= r.est_end + pd.DateOffset(months=lo)) &
                          (cands.pub_date <= r.est_end + pd.DateOffset(months=hi))]
            if len(cands):
                cands = cands.assign(gap=(cands.pub_date - r.est_end).abs()).sort_values(["gap", "sim"], ascending=[True, False])
                hit = cands.iloc[0]
        rows.append({
            "proc_id": r.proc_id, "buyer": r.buyer, "title": r.title, "cpv": r.cpv,
            "award_date": r.award_date, "award_pub": r.award_pub, "winner": r.winner, "winner_key": r.winner_key,
            "bids": r.bids, "value": r.value, "n_mods": r.n_mods, "framework": r.framework,
            "est_end": r.est_end, "end_basis": r.end_basis, "duration_m": r.duration_m,
            "hit": hit is not None,
            "new_pub": hit.pub_no if hit is not None else None,
            "new_proc": hit.proc_id if hit is not None else None,
            "new_date": hit.pub_date if hit is not None else pd.NaT,
            "new_title": hit.title if hit is not None else None,
        })
    out = pd.DataFrame(rows)
    out["offset_days"] = (out.new_date - out.est_end).dt.days          # when the tender came vs contract end
    out["warning_days"] = (out.new_date - out.award_date).dt.days      # how early the award notice told us
    return out


# --------------------------------------------------------------------------- playbook 2: building -> fit-out

BUILD_WORDS = re.compile(
    r"(koulu|päiväkoti|paivakoti|sairaala|terveysasema|kampus|yliopisto|kirjasto|monitoimitalo|"
    r"uudisrakennus|rakentaminen|laajennus|peruskorjaus|perusparannus|liikuntahalli|uimahalli|"
    r"school|hospital|campus|library|new building|construction of)", re.I)
FITOUT = {
    "39": "furniture & interiors", "32": "AV & telecom", "38": "lab & measuring instruments",
    "33": "medical equipment", "30": "IT & office machines", "37": "sports & play equipment",
    "31": "lighting & electrical", "48": "software", "42": "kitchen & industrial machinery",
}
NAME_STOP = GENERIC | set("""rakentaminen rakennusurakka urakka uudisrakennus laajennus peruskorjaus perusparannus
kokonaisurakka pääurakka rakennus rakennuttaminen talotekniikka sähköurakka lvi-urakka
koulu päiväkoti hankinta kaluste kalusteet irtokalusteet kalustus
prequalification prekvalifikation osallistumispyyntö osallistumishakemuspyyntö tarjouspyyntö
suorahankintailmoitus markkinavuoropuhelu kilpailutus upphandling udbud anbud hange""".split())


RARE = {}
WORD = re.compile(r"[^\W\d_]{4,}")


def set_rare(titles, max_df=25):
    """Proper names (a school, a site, a system) are learned from the corpus itself:
    - rare: the word stem occurs in at most `max_df` titles, and
    - never written in lower case in the middle of a title (common nouns are; place names are not)."""
    from collections import Counter
    df_count, lower = Counter(), set()
    for t in titles.dropna():
        words = WORD.findall(t)
        stems = set()
        for k, w in enumerate(words):
            st = w.lower()[:6]
            stems.add(st)
            if k > 0 and w.islower():
                lower.add(st)
        df_count.update(stems)
    RARE.clear()
    RARE.update({w: n for w, n in df_count.items() if n <= max_df and w not in lower})


def name_tokens(t, buyer=None):
    """Distinctive project-name words in a title (e.g. 'Koivupuhdon', 'Kaivokselan'), minus the buyer's own name."""
    drop = {w.lower()[:6] for w in WORD.findall(buyer or "")}
    return {w.lower()[:6] for w in WORD.findall(t or "")
            if len(w) >= 5 and w.lower() not in NAME_STOP and w.lower()[:6] in RARE and w.lower()[:6] not in drop}


def building_chain(p, idx, horizon_m=36):
    cn, by_id, by_name = idx
    set_rare(pd.concat([p.title, idx[0].title]))
    works = p[(p.cpv2 == "45") & p.title.fillna("").str.contains(BUILD_WORDS) & p.cn_date.notna()]
    rows = []
    for w in works.itertuples():
        cands = buyer_cns(w, by_id, by_name)
        if cands is None:
            continue
        sig = w.cn_date
        f = cands[(cands.cpv2.isin(FITOUT)) & (cands.pub_date > sig) &
                  (cands.pub_date <= sig + pd.DateOffset(months=horizon_m))]
        wt = name_tokens(w.title, w.buyer)
        for c in f.itertuples():
            shared = wt & name_tokens(c.title, c.buyer)
            rows.append({
                "works_proc": w.proc_id, "works_title": w.title, "works_pub": w.cn_pub, "buyer": w.buyer,
                "signal_date": sig, "works_value": w.value,
                "fitout_pub": c.pub_no, "fitout_title": c.title, "fitout_cpv": c.cpv, "fitout_kind": FITOUT[c.cpv2],
                "fitout_date": c.pub_date, "lag_days": (c.pub_date - sig).days,
                "shared_name": ", ".join(sorted(shared)) or None,
            })
    return works, pd.DataFrame(rows)


# --------------------------------------------------------------------------- playbook 3: bridge / direct award -> re-tender

def bridge_backtest(df, idx, horizon_m=24):
    """VEAT (direct award) or contract modification -> the buyer is stretching an old deal; a CN follows."""
    cn, by_id, by_name = idx
    mods = df[df.group == "mod"].drop_duplicates("proc_id")
    rows = []
    for m in mods.itertuples():
        cands = buyer_cns(m, by_id, by_name)
        hit = None
        if cands is not None:
            cands = cands[(cands.proc_id != m.proc_id) & (cands.pub_date > m.pub_date) &
                          (cands.pub_date <= m.pub_date + pd.DateOffset(months=horizon_m))]
            cands = same_need(m.cpv4, m.cpv3, tokens(m.title, m.buyer), cands)
            if len(cands):
                hit = cands.sort_values("pub_date").iloc[0]
        rows.append({
            "pub_no": m.pub_no, "notice_type": m.notice_type, "buyer": m.buyer, "title": m.title, "cpv": m.cpv,
            "signal_date": m.pub_date, "hit": hit is not None,
            "new_pub": hit.pub_no if hit is not None else None, "new_title": hit.title if hit is not None else None,
            "new_date": hit.pub_date if hit is not None else pd.NaT,
        })
    out = pd.DataFrame(rows)
    out["lag_days"] = (out.new_date - out.signal_date).dt.days
    out["observable"] = out.signal_date <= TODAY - pd.DateOffset(months=horizon_m)
    return out


# --------------------------------------------------------------------------- playbook 0: PIN (baseline)

def pin_backtest(df, idx, horizon_m=18):
    cn, by_id, by_name = idx
    pins = df[(df.group == "pin") & (df.notice_type == "pin-only")]
    rows = []
    for m in pins.itertuples():
        cands = buyer_cns(m, by_id, by_name)
        hit = None
        if cands is not None:
            cands = cands[(cands.pub_date > m.pub_date) & (cands.pub_date <= m.pub_date + pd.DateOffset(months=horizon_m))]
            cands = same_need(m.cpv4, m.cpv3, tokens(m.title, m.buyer), cands)
            if len(cands):
                hit = cands.sort_values("pub_date").iloc[0]
        rows.append({"pub_no": m.pub_no, "buyer": m.buyer, "title": m.title, "signal_date": m.pub_date,
                     "hit": hit is not None, "new_date": hit.pub_date if hit is not None else pd.NaT,
                     "new_pub": hit.pub_no if hit is not None else None})
    out = pd.DataFrame(rows)
    out["lag_days"] = (out.new_date - out.signal_date).dt.days
    out["observable"] = out.signal_date <= TODAY - pd.DateOffset(months=horizon_m)
    return out


# --------------------------------------------------------------------------- base rate

def base_rate(p, idx, window_m=12):
    """Chance that a buyer re-tenders the same need in an arbitrary 12-month window (no signal)."""
    cn, by_id, by_name = idx
    sample = p[p.award_date.notna()].sample(min(1500, p.award_date.notna().sum()), random_state=1)
    starts = pd.date_range("2024-03-01", TODAY - pd.DateOffset(months=window_m), freq="MS")
    rng = np.random.default_rng(1)
    hits = n = 0
    for r in sample.itertuples():
        cands = buyer_cns(r, by_id, by_name)
        s = starts[rng.integers(len(starts))]
        n += 1
        if cands is None:
            continue
        cands = cands[cands.proc_id != r.proc_id]
        cands = same_need(r.cpv4, r.cpv3, tokens(r.title, r.buyer), cands)
        hits += ((cands.pub_date >= s) & (cands.pub_date < s + pd.DateOffset(months=window_m))).any()
    return hits / n


# --------------------------------------------------------------------------- fair comparisons

def before_after(sig, idx, horizon_m=12):
    """For each signal, P(same buyer tenders the same need in the `horizon_m` months AFTER it)
    vs in the `horizon_m` months BEFORE it. Only signals where both windows are inside our data count.
    sig needs columns: proc_id, buyer, buyer_id, buyer_key, cpv4, cpv3, title, signal_date."""
    cn, by_id, by_name = idx
    h = pd.DateOffset(months=horizon_m)
    ok = (sig.signal_date - h >= DATA_START) & (sig.signal_date + h <= TODAY)
    after = before = 0
    for r in sig[ok].itertuples():
        c = buyer_cns(r, by_id, by_name)
        if c is None:
            continue
        c = c[c.proc_id != r.proc_id]
        c = same_need(r.cpv4, r.cpv3, tokens(r.title, r.buyer), c)
        after += ((c.pub_date > r.signal_date) & (c.pub_date <= r.signal_date + h)).any()
        before += ((c.pub_date < r.signal_date) & (c.pub_date >= r.signal_date - h)).any()
    n = int(ok.sum())
    return {"n": n, "after": after / n if n else None, "before": before / n if n else None,
            "lift": (after / before) if before else None}


def expiry_recall(p, idx, since="2026-01-01"):
    """Of contract notices published since `since`, how many had a predecessor contract (same buyer, same need)
    whose estimated end put this tender inside the predicted window [end-270d, end+90d]?"""
    cn, by_id, by_name = idx
    a = p[p.award_date.notna() & p.est_end.notna()]
    a_id = {k: g for k, g in a.groupby("buyer_id")}
    a_nm = {k: g for k, g in a.groupby("buyer_key")}
    target = cn[cn.pub_date >= since]
    rows = []
    for t in target.itertuples():
        parts = [x for x in (a_id.get(t.buyer_id), a_nm.get(t.buyer_key)) if x is not None]
        hit = None
        if parts:
            c = pd.concat(parts).drop_duplicates("proc_id")
            c = c[(c.proc_id != t.proc_id) & (c.award_date < t.pub_date - pd.Timedelta(days=60))]
            off = (t.pub_date - c.est_end).dt.days
            c = c[(off >= -270) & (off <= 90)]
            if len(c):
                sim = c.title.map(lambda x: jaccard(t.tok, tokens(x, t.buyer)))
                c = c[((c.cpv4 == t.cpv4) & (sim >= 0.2)) | (sim >= 0.5)]
                if len(c):
                    hit = c.sort_values("award_date").iloc[0]
        rows.append({"pub_no": t.pub_no, "pub_date": t.pub_date, "buyer": t.buyer, "title": t.title, "cpv": t.cpv,
                     "hit": hit is not None,
                     "prev_award_pub": hit.award_pub if hit is not None else None,
                     "prev_title": hit.title if hit is not None else None,
                     "prev_award_date": hit.award_date if hit is not None else pd.NaT,
                     "prev_end": hit.est_end if hit is not None else pd.NaT,
                     "prev_basis": hit.end_basis if hit is not None else None,
                     "prev_winner": hit.winner if hit is not None else None,
                     "prev_bids": hit.bids if hit is not None else None})
    out = pd.DataFrame(rows)
    out["warning_days"] = (out.pub_date - out.prev_award_date).dt.days
    out["offset_days"] = (out.pub_date - out.prev_end).dt.days
    return out


# --------------------------------------------------------------------------- playbook: failed procurement -> re-tender

def failed_retender(df, idx, horizon_m=6):
    """An award notice saying a lot got NO winner (BT-142 = clos-nw / open-nw) means the need is still open:
    the buyer has to tender it again. Control: award notices where every lot got a winner."""
    cn, by_id, by_name = idx
    can = df[df.group == "can"].drop_duplicates("proc_id")
    st = can.lot_status.fillna("")
    can = can.assign(failed=st.str.contains("nw"), all_failed=~st.str.contains("selec-w") & st.str.contains("nw"))
    can = can[st != ""]
    rows = []
    for m in can.itertuples():
        if m.pub_date + pd.DateOffset(months=horizon_m) > TODAY:
            continue
        cands = buyer_cns(m, by_id, by_name)
        hit = None
        if cands is not None:
            cands = cands[(cands.proc_id != m.proc_id) & (cands.pub_date > m.pub_date) &
                          (cands.pub_date <= m.pub_date + pd.DateOffset(months=horizon_m))]
            cands = same_need(m.cpv4, m.cpv3, tokens(m.title, m.buyer), cands)
            if len(cands):
                hit = cands.sort_values(["sim", "pub_date"], ascending=[False, True]).iloc[0]
        rows.append({"pub_no": m.pub_no, "buyer": m.buyer, "title": m.title, "cpv": m.cpv, "signal_date": m.pub_date,
                     "lot_status": m.lot_status, "failed": m.failed, "all_failed": m.all_failed, "hit": hit is not None,
                     "new_pub": hit.pub_no if hit is not None else None, "new_title": hit.title if hit is not None else None,
                     "new_date": hit.pub_date if hit is not None else pd.NaT, "sim": hit.sim if hit is not None else None})
    out = pd.DataFrame(rows)
    out["lag_days"] = (out.new_date - out.signal_date).dt.days
    return out
