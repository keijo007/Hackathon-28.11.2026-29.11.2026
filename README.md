# Breadcrumbs

Repository: https://github.com/keijo007/Hackathon-28.11.2026-29.11.2026

See public tenders coming before they are published, using only earlier public notices.
Built for Viran's "Win before the tender drops" challenge (PromptHack 05). The full write-up is in [WRITEUP.md](WRITEUP.md).

## Run

Requires Python 3.10+ with `pandas` and `numpy`. The TED API needs no key.

```
python fetch_ted.py FIN SWE DNK NOR EST   # ~205k eForms notices, Nov 2023 – today, into data/raw/
python run_all.py FIN SWE DNK NOR EST     # all playbooks + fair tests -> out/results_*.json and case CSVs
python chains.py FIN                      # discovered chain rules (support, direction, lag)
python holdout.py 2025-06-01 FIN SWE DNK NOR EST   # time machine: freeze on a past date, predict, score what followed
python density.py 2025-06-01              # trail density in the time machine (run after holdout.py)
python waves.py FIN SWE DNK NOR EST       # negative test: do buyers imitate each other?
python explain.py FIN 131676-2024         # evidence trace for one notice
python win_odds.py FIN SWE DNK NOR EST    # will the incumbent win again? challenger odds for contracts due
```

Finnish deep dives (run after `fetch_ted.py FIN` and `run_all.py FIN`, which caches `data/FIN_notices.pkl`):

```
python fetch_works_text.py FIN            # descriptions of Finnish construction notices (CPV 45)
python separate_procurement.py FIN        # "separate procurement" clauses in those descriptions
python analyze.py FIN                     # expiry backtest, event study, recall, building chain
python eval_expiry.py FIN                 # event study of calls around contract end dates
python name_miner.py FIN                  # first version of the project-name chain miner (pair counts)
python cpv_miner.py FIN                   # blind CPV-category miner: the negative result
```

Viran's dataset is gated: accept its terms on Hugging Face and log in with `hf auth login`. Then:

```
python get_viran_data.py                  # downloads to data/viran-hf (waits for the login)
python ted_to_national.py                 # TED construction/design notice -> later national fit-out call
python docs_playbook.py                   # client's separate procurements read from tender documents
```

## Files

| File | What |
|---|---|
| `fetch_ted.py` | Downloads calls, awards, PINs and modifications from the TED Search API v3 |
| `load.py` | Turns TED JSON into one row per notice (dates, buyer, CPV, durations, bids, lot results) |
| `playbooks.py` | Contract clock, failed → re-tender, need matching, fair before/after tests |
| `chains.py` | Proper-name learning, chain mining, precision, open-trail radar |
| `run_all.py` | Runs everything per country |
| `holdout.py` | Out-of-sample test: learns only from notices before a cutoff date, lists open trails and due contracts, scores them against later calls with a placebo |
| `density.py` | Splits the time-machine trails by how many notices named the project before the cutoff |
| `waves.py` | Tests whether first-time purchases spread from buyer to buyer (they do not), with a shuffled-month placebo |
| `ted_to_national.py` | Links TED construction/design notices to later national fit-out calls in Viran's dataset |
| `explain.py` | Prints the trace behind a flag |
| `win_odds.py` | Incumbent re-win rate per stand-in (bids, buyer history, framework) and a time-split logistic model; ranks contracts due in 18 months by the challenger's chance |
| `fetch_works_text.py` | Downloads the description text of construction notices from TED |
| `separate_procurement.py` | Finds "separate procurement" clauses in construction notices and checks for the follow-up call |
| `docs_playbook.py` | Reads the client's separate procurements from tender documents (urakkaohjelma, urakkarajaliite) in Viran's dataset |
| `get_viran_data.py` | Waits for a Hugging Face login, then downloads Viran's dataset to `data/viran-hf` |
| `analyze.py`, `eval_expiry.py`, `eval_segments.py` | Finnish backtests: expiry clock, event study, recall, fair comparisons |
| `name_miner.py` | First version of the project-name chain miner (pair counts, direction, lag) |
| `cpv_miner.py` | Blind CPV-category miner, kept because its negative result is part of the write-up |
| `out/predictions_2026-11-28.csv` | Open trails registered on 2026-11-28, with expected windows |
| `out/holdout_*.json`, `out/holdout_chains_*.csv`, `out/holdout_clock_*.csv` | Time-machine results for the cutoffs 2025-06-01 and 2025-12-01 |
| `out/win_odds_*.json`, `out/win_pairs_*.csv`, `out/win_odds_due_*.csv` | Incumbent odds: results, matched award pairs, contracts due with challenger chance |
| `out/holdout_handcheck_2025-06-01.csv` | 40 random time-machine hits checked by hand: same project or only a shared place name |
| `out/density_2025-06-01.json`, `out/waves_*.json` | Trail-density and peer-wave results |
