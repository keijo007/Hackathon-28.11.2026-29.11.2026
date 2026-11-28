# Breadcrumbs: public projects announce their own tenders

**Every tender leaves a trail of earlier public notices. We find that trail automatically, turn it into readable rules, and show on dated TED notices from five countries that the rules fire months before the tender drops.**

A school is not furnished out of nowhere. Kokkola published the architect's design contract for *Halkokarin monitoimitalo* 829 days before the building, HVAC and AV contracts. Merijärvi published the construction contract for *Koivupuhdon koulu* 748 days before *Koivupuhdon koulun irtokalustehankinta* (the school's loose furniture). Park maintenance in Solna, or dental implants for Tuomi Logistiikka, are not re-tendered out of nowhere either: the award notice two years earlier stated the end date.

Viran already sees prior-information notices (PINs) a few months ahead. These breadcrumbs appear **6–30 months** before the call, and they are already in public notices, so the same pipeline that collects tenders can collect them.

## Results at a glance

205,037 TED eForms notices (calls, awards, PINs, modifications), published Nov 2023 – Nov 2026, in Finland, Sweden, Denmark, Norway and Estonia. The same code runs in every country, with no language-specific rules.

| Playbook | Rule | Test | FI | SE | DK | NO | EE |
|---|---|---|---|---|---|---|---|
| **Design → construction** | A design or engineering contract (CPV 71) names a project → a construction call (CPV 45) names the same project | Share of design notices followed within 2 years | **34 %** | **27 %** | 14 % | 21 % | 20 % |
| | | Median warning | 365 d | 374 d | 426 d | 345 d | 443 d |
| **Contract clock** | The award's end date puts the re-tender in [end − 9 mo, end + 3 mo] | Share of 2026 calls that were on the clock | 6.6 % | 5.9 % | 2.7 % | 2.6 % | **24 %** |
| | | Median warning | 491 d | 644 d | 456 d | 489 d | 581 d |
| **Failed procurement → 2nd round** | Award notice: no lot got a winner → same buyer re-tenders the same need | Re-tender within 6 months: after a failed vs a normal award | 55 vs 9 % | 45 vs 11 % | 49 vs 7 % | 55 vs 12 % | 50 vs 21 % |
| *PIN (Viran's current lead)* | *PIN → call* | *Same buyer & need: 12 mo after vs 12 mo before* | *4.6 ×* | *4.5 ×* | *5.6 ×* | *3.5 ×* | *–* |

Across the five countries, 240 of 970 design notices that named a project (25 %) were followed by a construction call naming the same project within two years. The links cover 314 projects.

## 1. The core idea: projects keep their name

A public project keeps its proper name through its whole life: the design contract, the construction contract, the building-services contracts, and finally the furniture, AV and equipment tenders all name *Koskenkorvan koulu*. A name that appears in an early notice is a dated, public announcement of the tenders that follow.

### Finding the angles automatically: the chain miner

We do not hard-code "building → furniture". `chains.py` discovers chains from the notices themselves:

1. **Learn proper names from the corpus, in any language.** A word counts as a project name if it appears in at most 25 titles in the country **and** is never written in lower case in the middle of a title. Common nouns fail the second test ("päärakennus", "library", "bedrock"). Place and project names pass ("Koivupuhdon", "Halkokarin", "Smörslottsgatan", "Tunaskolan"). Words from the buyer's own name are excluded.
2. **Link notices from the same buyer that share a name** and are 60–1,100 days apart.
3. **Count each pair (earlier notice's CPV division → later call's CPV division) once per project**, and compare it with the same pair in reverse order. Real chains are directional: in Finland a design contract came before the construction call in 85 projects, and after it in 50.
4. **Keep the directional pairs as rules.** For each rule, learn the lag window (25th–75th percentile). Measure precision: of all precursor notices old enough to watch for two years, how many were followed.

Without being told, the miner rediscovers design → construction, construction → furniture, kitchen and medical equipment, IT consulting → software, and R&D services → lab instruments. This is the "way to find such angles again and again". Run it on a new country or a new data source and it returns that market's own chains, each with its support, direction and lag.

### Proof: signal public on date X, call published on date Y

Every notice below was checked against the live TED API; the links open the notice.

| Country | Signal (date X) | Call (date Y) | Warning |
|---|---|---|---|
| FI | Kokkola, design: *Halkokarin Monitoimitalo*, [131676-2024](https://ted.europa.eu/en/notice/-/detail/131676-2024), 2024-03-04 | *Halkokarin koulun ja päiväkodin Sähkö ja AV-urakka* (plus building and HVAC contracts the same day), [399579-2026](https://ted.europa.eu/en/notice/-/detail/399579-2026), 2026-06-11 | 829 days |
| FI | Vantaa, design: *Kaivokselan koulun muutos- ja korjaustöiden pää- ja arkkitehtisuunnittelu*, [114769-2024](https://ted.europa.eu/en/notice/-/detail/114769-2024), 2024-02-23 | *Kaivokselan koulu korjaus ja tilamuutokset, ilmanvaihtourakka*, [619499-2026](https://ted.europa.eu/en/notice/-/detail/619499-2026), 2026-09-09 | 929 days |
| SE | Göteborg, design: *Generalkonsultuppdrag projektering – Smörslottsgatan nybyggnad förskola*, [716682-2023](https://ted.europa.eu/en/notice/-/detail/716682-2023), 2023-11-24 | *Smörslottsgatan 69 förskola nybyggnad*, [812034-2025](https://ted.europa.eu/en/notice/-/detail/812034-2025), 2025-12-08 | 745 days |
| SE | Locum (Stockholm region), design: *Generalkonsultuppdrag för ventilationsombyggnader på Huddinge sjukhusområde*, [352123-2024](https://ted.europa.eu/en/notice/-/detail/352123-2024), 2024-06-14 | *Huddinge Sjukhusområde för ombyggnation av ventilation i byggnad C1*, [657889-2025](https://ted.europa.eu/en/notice/-/detail/657889-2025), 2025-10-08 | 481 days |
| FI | Merijärvi, construction: *Koivupuhdon koulu, uudisrakennus*, [148546-2024](https://ted.europa.eu/en/notice/-/detail/148546-2024), 2024-03-12 | *Koivupuhdon koulun irtokalustehankinta*, [216634-2026](https://ted.europa.eu/en/notice/-/detail/216634-2026), 2026-03-30 | 748 days |
| FI | Ilmajoki, construction: *Koskenkorvan koulu*, [690685-2024](https://ted.europa.eu/en/notice/-/detail/690685-2024), 2024-11-13 | *Koskenkorvan uuden koulun irtokalustehankinta*, [753750-2026](https://ted.europa.eu/en/notice/-/detail/753750-2026), 2026-10-30 | 716 days |
| FI | Pielavesi, construction: *Opinportin uudisrakennus ja peruskorjaus*, [224259-2025](https://ted.europa.eu/en/notice/-/detail/224259-2025), 2025-04-08 | *Opinportin keittiölaite- ja kalustehankinta*, [703279-2026](https://ted.europa.eu/en/notice/-/detail/703279-2026), 2026-10-12 | 552 days |
| SE | Vellinge, construction: *Lilla Tångvallaskolan*, [746888-2023](https://ted.europa.eu/en/notice/-/detail/746888-2023), 2023-12-08 | *Upphandling av möbler till Tångvalla förskola*, [275603-2025](https://ted.europa.eu/en/notice/-/detail/275603-2025), 2025-04-29 | 508 days |
| SE | Luleå, construction: *Tunaskolan om- och tillbyggnad*, [609213-2025](https://ted.europa.eu/en/notice/-/detail/609213-2025), 2025-09-18 | *Möbler till Tunaskolans nya lokaler*, [664136-2026](https://ted.europa.eu/en/notice/-/detail/664136-2026), 2026-09-28 | 375 days |

**Signal on TED, call on the national portal.** Measured on TED alone, construction → fit-out precision is only 2.6 % (49 of 1,875 construction notices naming a site). Furniture, AV and kitchen purchases for one school usually fall below the EU threshold and run on national portals, while the construction contract that announces them is above the threshold and on TED. We checked this against the national notices in Viran's dataset (Hilma, Doffin, e-Avrop/Mercell and the Estonian procurement register, RHR). There, 23 fit-out calls in 4 countries named a project whose TED construction or design notice had appeared a median of **492 days** earlier:

| Country | TED signal (date X) | National call (date Y) | Warning |
|---|---|---|---|
| FI | Kouvola, *Kaunisnurmen päiväkoti uudisrakennus*, [597686-2025](https://ted.europa.eu/en/notice/-/detail/597686-2025), 2025-09-12 | Hilma: *Kaunisnurmen päiväkodin irtokalustehankinta*, [2026-08-19](https://www.hankintailmoitukset.fi/fi/public/procedure/36096/enotice/55159/) | 341 days |
| FI | Lahti, *LIPA Harjun stadionin peruskorjaus ja uusi katsomo* (design), [144867-2024](https://ted.europa.eu/en/notice/-/detail/144867-2024), 2024-03-11 | Hilma: *LIPA Harjun stadionin liikuntavälineet*, [2026-03-20](https://www.hankintailmoitukset.fi/fi/public/procedure/29530/enotice/44284/) | 739 days |
| FI | Helsinki, *Uudisrakennus, Jakomäki* (new service house), [444701-2024](https://ted.europa.eu/en/notice/-/detail/444701-2024), 2024-07-24 | Hilma: *Kuntosalilaitekokonaisuus Jakomäen uuteen palvelutaloon*, [2026-03-04](https://www.hankintailmoitukset.fi/fi/public/procedure/28527/enotice/42808/) | 588 days |
| NO | Kristiansand, *Turnkey contract – Randesund welfare centre*, [293394-2024](https://ted.europa.eu/en/notice/-/detail/293394-2024), 2024-05-17 | Doffin: *Møbler og inventar til Randesund omsorgssenter*, [2026-04-30](https://doffin.no/en/Notice/Details/2026-107963) | 713 days |
| NO | Sykehuset Østfold, *Expanded emergency reception and MR building to Kalnes*, [487079-2024](https://ted.europa.eu/en/notice/-/detail/487079-2024), 2024-08-13 | Doffin: *Kabinettvaskemaskin til Sykehuset Østfold Kalnes*, [2026-10-15](https://doffin.no/en/Notice/Details/2026-116108) | 793 days |
| EE | Tallinn, *Tallinna Huvikeskus Kullo ehitustööd*, [101617-2025](https://ted.europa.eu/en/notice/-/detail/101617-2025), 2025-02-14 | RHR: *Tallinna Huvikeskus Kullo ostumööbel*, [2026-03-26](https://riigihanked.riik.ee/rhr-web/#/procurement/10009744/general-info) | 405 days |

Kaunisnurmi was on our TED-only radar as an open trail, and its outcome is on Hilma, inside the learned window. Viran collects both sides, so this is the playbook where Viran's own data adds the most. Viran's dataset is a sample, so 23 is a floor, not a precision estimate. (`ted_to_national.py`; we dropped 2 false links where the shared word was a place name, not a project.)

## 2. Contract clock: the old award notice says when the new tender is due

Award notices carry the contract's end date, its start and duration, or the years in the title ("Kuljetuspalvelut 2024–2026"). From these we estimate an end date for 62–84 % of awarded contracts, depending on the country. Across the five countries, 1,669 of the 26,382 calls published in 2026 (6.3 %) had a predecessor contract that was on the clock: same buyer, same need, ending within the predicted window. In Estonia, where buyers publish small contracts to TED too, the share is 24 %. Those calls were visible a median of 456–644 days in advance.

| Country | Old award (date X) | New call (date Y) | Warning |
|---|---|---|---|
| FI | Tuomi Logistiikka, *Hammasimplantit ja hammaskirurgian biomateriaalit*, [548830-2024](https://ted.europa.eu/en/notice/-/detail/548830-2024), 2024-09-12, ends 2026-05-30, **1 bid** | same title, [374072-2026](https://ted.europa.eu/en/notice/-/detail/374072-2026), 2026-06-01 | 627 days |
| FI | Päijät-Häme wellbeing county, *Vammaisten päiväaikaisen toiminnan kuljetukset*, [659198-2024](https://ted.europa.eu/en/notice/-/detail/659198-2024), 2024-10-30, ends 2026-12-31, **1 bid** | same title, [392142-2026](https://ted.europa.eu/en/notice/-/detail/392142-2026), 2026-06-09 | 587 days |
| SE | Solna stad, *Parkskötsel och renhållning*, [91555-2024](https://ted.europa.eu/en/notice/-/detail/91555-2024), 2024-02-13, ends 2026-04-30 | same title, [419510-2026](https://ted.europa.eu/en/notice/-/detail/419510-2026), 2026-06-18 | 856 days |
| SE | Jordbruksverket, *Upphandling av aktiviteter för bevarande av hotade husdjursraser*, [394602-2024](https://ted.europa.eu/en/notice/-/detail/394602-2024), 2024-07-03, ends 2026-06-23, **1 bid** | same title, [643541-2026](https://ted.europa.eu/en/notice/-/detail/643541-2026), 2026-09-18 | 807 days |

**Weak incumbents.** Single-bid awards make up 21–29 % of awards in the Nordic countries and 40 % in Estonia. In Finnish re-tenders we could match, a contract that once had one bid got one bid again in 33 % of cases, against 7.5 % for contracts that had competition. The sample is small (n = 18), so treat it as indicative. Lock-in persists, which is why a challenger has to engage before the call is written.

**Honest limit.** On TED alone the clock is real but modest: in Finland, re-tenders are 1.4 × more frequent in the months around a contract's end than at other times. eForms fields only exist from November 2023, so 4-year frameworks signed earlier are invisible. Many re-tenders also run nationally or through central purchasing bodies (Hansel, Sansia). Viran's longer national history would raise coverage directly.

## 3. Failed procurement → second round

When an award notice says that no lot got a winner (eForms BT-142 "closed, no winner"), the need is still open. In all five countries the same buyer published a call for the same need within 6 months after about half of such notices (45–55 %), against 7–12 % after normal awards (21 % in Estonia). The re-tender follows fast, with a median of 14–36 days. Its value is that the complete first-round tender documents are already public: a supplier can find out why it failed and have a compliant bid ready before the second call opens.

Example: Lapin hyvinvointialue, *Kotiin annettavat turvalaitteet, hälytysten vastaanottopalvelu…*: no-award notice [358207-2026](https://ted.europa.eu/en/notice/-/detail/358207-2026) on 2026-05-27, then the new call [372130-2026](https://ted.europa.eu/en/notice/-/detail/372130-2026) on 2026-06-01.

## 4. What did not work, and why that matters

We tested every signal the same way: same buyer, same need, 12 months after the signal against 12 months before it (Finland).

- **Direct awards (VEAT) are an anti-signal: 0.44 ×.** A buyer who bought directly has covered the need, so no tender is coming. Use it to suppress false alarms.
- **Contract modifications: 1.15 ×.** Too weak to use.
- **CPV categories alone are too blunt.** "Construction at a buyer → furniture at the same buyer" barely beats chance, because big buyers buy everything all the time. The shared project name is what makes a link real.
- **Loose matching inflates results.** Our first expiry test reported 49 % "re-tendered" against a 47 % chance level. Requiring the same CPV class *and* overlapping title words, and comparing against a placebo window, is what produced the honest figures above.

## 5. Predictions registered on 2026-11-28

The same rules, run forward, list 3,983 open trails: a precursor notice names a project, and the follow-up call has not appeared yet. Each comes with its expected window and the sentence that explains it, in `out/predictions_2026-11-28.csv`. A sample of schools whose construction is under way and whose fit-out call has not been published:

| Country | Evidence notice | Project | Expected fit-out call |
|---|---|---|---|
| FI | [518250-2025](https://ted.europa.eu/en/notice/-/detail/518250-2025) | Helsinki, Kannelmäen peruskoulu, replacement new build | by Jan 2027 |
| FI | [830865-2025](https://ted.europa.eu/en/notice/-/detail/830865-2025) | Vantaa, Itä-Hakkilan koulu, renovation and extension | by May 2027 |
| FI | [659909-2025](https://ted.europa.eu/en/notice/-/detail/659909-2025) | Varkaus, Kankun koulu, new build | by Mar 2027 |
| FI | [12331-2026](https://ted.europa.eu/en/notice/-/detail/12331-2026) | Vaasa, Isolahden koulu, extension | by Jun 2027 |
| SE | [812034-2025](https://ted.europa.eu/en/notice/-/detail/812034-2025) | Göteborg, Smörslottsgatan 69 förskola, new build | by Feb 2027 |
| SE | [611354-2025](https://ted.europa.eu/en/notice/-/detail/611354-2025) | Botkyrka, Björkhaga skola, rebuild and new sports hall | by Dec 2026 |
| SE | [18743-2026](https://ted.europa.eu/en/notice/-/detail/18743-2026) | Gossagården, new school | by Apr 2027 |

These are falsifiable. As Section 1 shows, most fit-out calls will surface on national portals rather than TED, which is exactly the data Viran has. We also checked: none of these seven has a fit-out call on TED yet (TED full-text search, 2026-11-28).

## 6. Interpretability: every flag is a trace

There are no model weights, only rules and the notices that triggered them. `python explain.py FIN 131676-2024` prints:

```
SIGNAL  131676-2024  2024-03-04  Kokkolan kaupunki
        "Halkokarin Monitoimitalo"  (CPV 71000000: architecture & engineering)
        project-name word 'halkok…': used in 6 titles nationwide, never written in lower case
        mid-sentence -> treated as a proper name
FOLLOW  399579-2026  2026-06-11  +829 days  CPV 45000000: construction works
        "Halkokarin koulun ja päiväkodin Sähkö ja AV-urakka"
FOLLOW  399813-2026  2026-06-11  +829 days  "Halkokarin koulun ja päiväkodin LVIA-urakka"
FOLLOW  401493-2026  2026-06-11  +829 days  "Halkokarin koulun ja päiväkodin rakennusurakka"
```

Each contract-clock flag likewise shows the award notice, which field gave the end date (stated end, start + duration, or years in the title), the bid count, and the window.

## 7. How a supplier uses it to win (bonus)

| Signal | When | What the supplier does |
|---|---|---|
| Design contract names a project | ~12 months (often 6–18) before the construction call | Contact the architect and engineer who now write the specification; supply product data and BIM objects so your solution becomes the reference design. |
| Construction contract names a school or hospital | 6–24 months before the fit-out call | Meet the user organisation (principal, ward head) while furniture, AV and lab needs are being listed; offer showroom visits and lifecycle-cost comparisons; join the market dialogue. |
| Contract clock, especially with a single-bid incumbent | 6–18 months before the end date | Prepare references and pricing; ask the buyer about market consultation; make sure the new specification is not written around the incumbent. |
| Failed procurement | days to weeks | Download the first-round documents, find out why it failed, and be ready when the second call opens. |
| Direct award (VEAT) | — | Don't chase: the need is covered. |

## Reproduce

Code and outputs: https://github.com/keijo007/Hackathon-28.11.2026-29.11.2026

```
python fetch_ted.py FIN SWE DNK NOR EST   # public TED Search API v3, no key needed
python run_all.py FIN SWE DNK NOR EST     # every playbook, fair tests, cases -> out/
python chains.py FIN                      # the discovered chain rules
python explain.py FIN 131676-2024         # evidence trace for one notice
```

Code: `load.py` (TED JSON → tables), `playbooks.py` (contract clock, failed → re-tender, fair tests), `chains.py` (proper-name learning, chain mining, precision, radar), `run_all.py`, `explain.py`.
