"""Playbook 3b: the client's separate procurements, read from tender DOCUMENTS (Viran's document set).

Finnish construction and design tenders carry a contract programme (urakkaohjelma) and a contract-scope
appendix (urakkarajaliite / hankintaraja- ja vastuunjakotaulukko). Their section "Tilaajan hankinnat ja
erillisurakat" lists what the client will buy separately: furniture, AV, locks, lab gases, artificial turf...
Each listed item is a future tender, announced in a public document on the day the construction tender opens.

Rule:
 1. In documents of construction (CPV 45) and design (CPV 71) tenders, find every mention of
    erillishankinta / tilaajan hankinnat / käyttäjän hankinnat / hankitaan erikseen, and read the text
    from 150 characters before to 700 characters after it.
 2. In that window, look for named items from a fixed dictionary (ITEMS below).
 3. Flag "<item> for <project>" as a future tender, with the sentence as evidence.
 4. Proof: a later notice (TED or a national portal) from the same buyer that names the project and the item.

python docs_playbook.py
"""
import os
import re
import warnings

import duckdb
import pandas as pd

import playbooks as pb

warnings.filterwarnings("ignore")
# Viran's dataset (gated: accept its terms first); get_viran_data.py downloads it to data/viran-hf
D = os.environ.get("VIRAN_DATA", "data/viran-hf/data").rstrip("/") + "/"
if not os.path.exists(D + "documents.parquet"):
    D = "../tender-radar/data/viran-hf/data/"

ANCHOR = re.compile(r"erillishankin\w*|tilaajan hankin\w*|käyttäjän hankin\w*|rakennuttajan hankin\w*|"
                    r"vuokralaisen erillis\w*|hankitaan erikseen|erillisenä hankintana|erillisurak\w*", re.I)
# item -> (pattern in the document window, pattern in a later notice title)
ITEMS = {
    "loose furniture": (r"irtokalust|irtokaluste|huonekalu|kalustus|kalusteet", r"kalust|huonekalu|möbler|furniture"),
    "AV & displays": (r"\bav[- ]|av-tekn|av-laitt|älytaulu|infonäyt|näyttö|kaiutinjärj|äänentoist", r"\bav\b|av-|näyttö|audio|älytaulu|äänentoist"),
    "kitchen equipment": (r"keittiölaitt|keittiökalust|suurkeitti|ammattikeitti", r"keittiö"),
    "building automation": (r"rakennusautomaat|automaatiourak", r"automaat"),
    "locks & access control": (r"lukitus|kulunvalvon|murtoilmais|heloitus|iloq", r"lukitus|kulunvalv|murto|heloitus"),
    "fire alarm & sprinklers": (r"paloilmoit|sprinkler", r"paloilmoit|sprinkler"),
    "lab gases & neutralisation": (r"kaasujärjest|tyhjiöjärjest|neutraloin|laboratoriokalust", r"kaasu|tyhjiö|neutralo|laborator"),
    "medical & care equipment": (r"potilasnost|nostolait|hoitosäng|lääkintälait|kutsujärjest|hoitajakutsu", r"nosto|sänky|sängy|lääkint|kutsujärj"),
    "playground & sports": (r"leikkivälin|tekonurmi|liikuntavälin|kuntosalilait|ulkokuntosal", r"leikki|tekonurmi|liikunta|kuntosali"),
    "signage": (r"opaste", r"opaste"),
    "laundry & cleaning machines": (r"pyykki|pesukone|siivouskone", r"pesukone|pyykki|siivouskone"),
}
GENERIC_BUYER = {"kaupun", "kunta", "kunnan", "kaupung", "hyvinv", "alue", "alueen", "oy", "oyj", "liikel", "toimia",
                 "kiinte", "suomi", "suomen", "keski", "etelä", "pohjoi", "länsi", "itä"}


ACR = re.compile(r"(?<![A-Za-zÅÄÖåäö])(?=[A-Za-zÅÄÖåäö]*[A-ZÅÄÖ][A-Za-zÅÄÖåäö]*[A-ZÅÄÖ])[A-Za-zÅÄÖåäö]{3,8}(?![A-Za-zÅÄÖåäö])")
COMMON_ACR = {"KVR", "PJU", "LVIA", "LVI", "HUSK", "DPS", "SR", "OY", "AV", "ICT", "EU", "TED", "PIN"}


def proj_names(title, buyer):
    """Project-name keys: rare title words (playbooks.name_tokens) plus acronyms such as WBG or SiPFAB."""
    acr = {a.lower() for a in ACR.findall(title or "") if a.upper() not in COMMON_ACR}
    return pb.name_tokens(title, buyer) | acr


def btok(s):
    return {w[:6] for w in re.findall(r"[a-zåäö]{4,}", (s or "").lower())} - GENERIC_BUYER


def main():
    con = duckdb.connect()
    docs = con.execute(f"""
        select d.tender_id, d.filename, d.text, n.title, n.buyer_name, n.first_pub, n.cpv, n.ref
        from '{D}documents.parquet' d
        join (select tender_id, any_value(title) title, any_value(buyer_name) buyer_name,
                     min(published_at)::date first_pub, any_value(cpv_codes[1]) cpv,
                     arg_min(notice_ref, published_at) ref
              from '{D}notices.parquet' where country='FI' group by 1) n using(tender_id)
        where (n.cpv like '45%' or n.cpv like '71%')""").df()
    flags = []
    for r in docs.itertuples():
        t = r.text or ""
        for m in ANCHOR.finditer(t):
            win = t[max(0, m.start() - 150): m.end() + 700]
            low = win.lower()
            for item, (dpat, tpat) in ITEMS.items():
                if re.search(dpat, (r.title or "").lower()) or re.search(tpat, (r.title or "").lower()):
                    continue  # the tender's own subject, not a separate purchase
                im = re.search(dpat, low)
                if im:
                    i = im.start()
                    flags.append({"tender_id": str(r.tender_id), "project": r.title, "buyer": r.buyer_name,
                                  "signal_date": r.first_pub, "signal_ref": r.ref, "cpv": r.cpv, "file": r.filename, "item": item,
                                  "evidence": re.sub(r"\s+", " ", win[max(0, i - 160): i + 160]).strip()})
    fl = pd.DataFrame(flags).drop_duplicates(["tender_id", "item"])
    print(f"documents of construction/design tenders: {docs.tender_id.nunique()} tenders, {len(docs)} files")
    print(f"flags (tender x item): {len(fl)} across {fl.tender_id.nunique()} tenders")
    print(fl.item.value_counts().to_string())

    # later notices: Viran national + TED notices in the sample, plus our full TED Finland pull
    nat = con.execute(f"""select notice_ref ref, title, buyer_name buyer, published_at::date d, url, source, notice_type
                          from '{D}notices.parquet' where country='FI' and title is not null""").df()
    ted = pd.read_pickle("data/FIN_notices.pkl")
    ted = ted[ted.group.isin(["cn", "pin"])].drop_duplicates("pub_no")
    ted = pd.DataFrame({"ref": "ted:FI:" + ted.pub_no, "title": ted.title, "buyer": ted.buyer, "d": ted.pub_date.dt.date,
                        "url": "https://ted.europa.eu/en/notice/-/detail/" + ted.pub_no, "source": "ted", "notice_type": ted.notice_type})
    later = pd.concat([nat, ted]).drop_duplicates(["title", "d"])
    pb.set_rare(pd.concat([later.title, docs.drop_duplicates("tender_id").title]))
    later["names"] = [proj_names(t, b) for t, b in zip(later.title, later.buyer)]
    later["btok"] = later.buyer.map(btok)

    out = []
    for f in fl.itertuples():
        names = proj_names(f.project, f.buyer)
        bt = btok(f.buyer)
        tpat = ITEMS[f.item][1]
        c = later[(pd.to_datetime(later.d) > pd.to_datetime(f.signal_date)) &
                  later.btok.map(lambda x: bool(x & bt)) &
                  later.names.map(lambda x: bool(x & names)) &
                  later.title.str.contains(tpat, case=False, regex=True)]
        c = c[c.title != f.project]
        hit = c.sort_values("d").iloc[0] if len(c) else None
        out.append({**f._asdict(), "project_words": ", ".join(sorted(names)),
                    "hit": hit is not None,
                    "follow_ref": hit.ref if hit is not None else None, "follow_title": hit.title if hit is not None else None,
                    "follow_date": hit.d if hit is not None else None, "follow_url": hit.url if hit is not None else None})
    o = pd.DataFrame(out).drop(columns=["Index"])
    o["lag_days"] = (pd.to_datetime(o.follow_date) - pd.to_datetime(o.signal_date)).dt.days
    o.to_csv("out/docs_separate_FI.csv", index=False)
    print(f"\nconfirmed by a later notice naming project + item: {o.hit.sum()} of {len(o)}")
    for r in o[o.hit].sort_values("lag_days", ascending=False).itertuples():
        print(f"\n{r.signal_date} {r.signal_ref} | {r.buyer[:35]} | {r.project[:80]}\n   item={r.item} file={r.file[:50]}\n   evidence: …{r.evidence[:260]}…"
              f"\n   → {r.follow_date} {r.follow_ref} {r.follow_title[:90]} ({r.lag_days}d)")
    print("\n=== open flags (sample) ===")
    for r in o[~o.hit].drop_duplicates("tender_id").head(25).itertuples():
        print(f"{r.signal_date} | {r.buyer[:30]} | {r.project[:60]} | {r.item} | …{r.evidence[:150]}…")


if __name__ == "__main__":
    main()
