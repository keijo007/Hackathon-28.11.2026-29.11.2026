"""Trail density: does a project with more preparatory notices reach construction more often?

Reads the time-machine output of holdout.py (design -> construction, frozen on the cutoff) and splits the
open trails by how many notices with the project's name the buyer had published before the cutoff.

python density.py 2025-06-01
"""
import glob, json, sys
from pathlib import Path
import pandas as pd

HERE = Path(__file__).parent
AGENCIES = "Trafikverket|V.yl.virasto|Vejdirektoratet|Statens vegvesen|Bane NOR|Transpordiamet"

def table(x):
    t = x.groupby("density", observed=True).agg(projects=("hit", "size"), came_true=("hit", "mean"),
                                                placebo=("placebo_hit", "mean"))
    t[["came_true", "placebo"]] = (100 * t[["came_true", "placebo"]]).round(1)
    return t

if __name__ == "__main__":
    C = sys.argv[1] if len(sys.argv) > 1 else "2025-06-01"
    d = pd.concat(pd.read_csv(f) for f in glob.glob(str(HERE / "out" / f"holdout_chains_*_{C}.csv")))
    d = d[d.a_cpv2 == 71].copy()
    d["density"] = pd.cut(d.n_signals, [0, 1, 2, 10**6], labels=["1", "2", "3+"])
    res = {}
    for name, x in [("all buyers", d), ("without road and rail agencies", d[~d.buyer.str.contains(AGENCIES, regex=True)])]:
        t = table(x); print(f"\n{name}\n{t.to_string()}"); res[name] = t.reset_index().to_dict("records")
    (HERE / "out" / f"density_{C}.json").write_text(json.dumps(res, indent=1, default=str))
