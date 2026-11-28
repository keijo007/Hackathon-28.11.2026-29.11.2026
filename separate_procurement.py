"""Playbook: 'separate procurement' clauses in construction notices.

Finnish construction notices often say which parts the client will buy separately
("rakennusautomaatio on tilaajan erillishankinta", "irtokalusteet hankitaan erikseen").
That sentence is a public, dated announcement of a future tender. We extract the item and the project,
then look for the later tender from the same buyer that names the same project or the same item.

python separate_procurement.py FIN
"""
import json
import re
import sys

import pandas as pd

import playbooks as pb
from load import pick_lang, norm_name, to_date

CLAUSE = re.compile(
    r"(?P<before>[^.;:]{0,90}?)\b(?:on|ovat|toteutetaan|hankitaan|tehdään|kilpailutetaan)?\s*(?:tilaajan|rakennuttajan|kaupungin|kunnan)?\s*"
    r"(?P<kw>erillis\w*hankin\w*|hankitaan erikseen|erikseen hankittav\w*|ei sisälly urakkaan|eivät sisälly urakkaan|procured separately)"
    r"(?P<after>[^.]{0,160})", re.I)

# items a supplier would care about, with the words that identify them in a later tender title
ITEMS = {
    "furniture": r"irtokalust|kalust|furniture",
    "fixed furniture": r"kiintokalust",
    "kitchen equipment": r"keittiölaitt|keittiökalust|suurtalouskeitti",
    "AV & ICT": r"av-laitt|av-järjest|av-tekn|audiovisu|tietoverk|ict|näyttö|data",
    "building automation": r"rakennusautomaat|automaatiourak|automaatio",
    "process & water treatment": r"vedenkäsittel|prosessi|koneisto|puhdistam",
    "lab equipment": r"laboratorio",
    "signage & art": r"opaste|taide|signage",
    "playground & sports": r"leikkivälin|liikuntavälin|kuntosali|varust",
    "security": r"kulunvalv|turvajärjest|valvontakamer|lukitus",
    "elevators": r"hissi",
    "solar & energy": r"aurinko|lämpöpump|maalämpö",
    "demolition": r"purku|purkaminen",
    "design": r"suunnittel",
}


def text_of(r):
    parts = []
    for k in ["description-proc", "description-lot"]:
        v = r.get(k)
        if isinstance(v, dict):
            for x in v.values():
                parts += x if isinstance(x, list) else [x]
    return " ".join(p for p in parts if p)


def main(countries):
    tag = "_".join(countries)
    rows = []
    for c in countries:
        for line in open(f"data/raw/{c}_works_text.jsonl", encoding="utf-8"):
            r = json.loads(line)
            t = text_of(r)
            title = pick_lang(r.get("title-proc"))
            buyer = pick_lang(r.get("buyer-name"))
            for m in CLAUSE.finditer(t):
                window = (m.group("before") + " " + m.group("kw") + " " + m.group("after")).lower()
                items = [k for k, pat in ITEMS.items() if re.search(pat, window)]
                rows.append({"pub_no": r["publication-number"], "date": to_date(r["publication-date"]), "buyer": buyer,
                             "buyer_key": norm_name(buyer), "buyer_id": (r.get("buyer-identifier") or [None])[0],
                             "title": title, "clause": window.strip()[:300], "items": items})
    cl = pd.DataFrame(rows)
    cl = cl[cl["items"].map(bool)].drop_duplicates(["pub_no", "clause"])
    # one row per announced (notice, item); drop items that are the construction work itself
    cl = cl.explode("items").rename(columns={"items": "item"})
    cl = cl[~cl.item.isin(["design", "demolition"])].drop_duplicates(["pub_no", "item"])
    # keep the earliest notice per project+item (a project republishes the same text in several notices)
    cl = cl.sort_values("date").drop_duplicates(["buyer_key", "title", "item"])

    df = pd.read_pickle(f"data/{tag}_notices.pkl")
    pb.set_rare(df.title)
    cn = df[df.group.isin(["cn", "pin"])].drop_duplicates("pub_no")
    by_buyer = {k: g for k, g in cn.groupby("buyer_key")}
    by_id = {k: g for k, g in cn.groupby("buyer_id")}
    out = []
    for r in cl.itertuples():
        cands = pd.concat([x for x in (by_buyer.get(r.buyer_key), by_id.get(r.buyer_id)) if x is not None] or [cn.head(0)])
        cands = cands.drop_duplicates("pub_no")
        cands = cands[(cands.pub_date > r.date + pd.Timedelta(days=14)) & (cands.cpv.str[:2] != "45") | (
            (cands.pub_date > r.date + pd.Timedelta(days=14)) & cands.title.fillna("").str.contains(ITEMS[r.item], case=False))]
        proj = pb.name_tokens(r.title, r.buyer)
        hit = None
        if len(cands) and proj:
            same_proj = cands[[bool(proj & pb.name_tokens(t, b)) for t, b in zip(cands.title, cands.buyer)]]
            same_item = same_proj[same_proj.title.fillna("").str.contains(ITEMS[r.item], case=False)]
            pick = same_item if len(same_item) else None
            if pick is not None and len(pick):
                hit = pick.sort_values("pub_date").iloc[0]
        out.append({**r._asdict(), "project_words": ", ".join(sorted(proj)),
                    "hit": hit is not None,
                    "next_pub": hit.pub_no if hit is not None else None,
                    "next_title": hit.title if hit is not None else None,
                    "next_date": hit.pub_date if hit is not None else pd.NaT})
    out = pd.DataFrame(out).drop(columns=["Index"])
    out["lag_days"] = (out.next_date - out.date).dt.days
    out["observable_12m"] = out.date <= pb.TODAY - pd.DateOffset(months=12)
    out.to_csv(f"out/separate_{tag}.csv", index=False)
    o = out[out.observable_12m]
    print(f"announced separate items: {len(out)}  (observable 12m: {len(o)})  -> followed by a named tender: {o.hit.mean():.0%}, median lag {o[o.hit].lag_days.median():.0f}d")
    print(out.item.value_counts().to_string())
    pd.set_option("display.width", 250)
    for r in out[out.hit].sort_values("lag_days", ascending=False).itertuples():
        print(f"\n{r.date.date()} {r.pub_no} | {r.buyer[:30]} | {r.title[:70]}\n   item={r.item}  clause: …{r.clause[:170]}…\n   → {r.next_date.date()} {r.next_pub} {r.next_title[:80]}  ({r.lag_days}d)")


if __name__ == "__main__":
    main(sys.argv[1:] or ["FIN"])
