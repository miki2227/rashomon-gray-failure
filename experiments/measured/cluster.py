"""The third Kubernetes run again: which part of the result comes from the correction, and which from later steps?

Every localizer gets the same evidence, and each one also gets every later step (direct evidence and consolidation).

    python experiments/measured/cluster.py --data data/real3      # once: raw logs to evidence graphs
"""

import argparse
import glob
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments"), str(ROOT / "experiments/measured"), str(ROOT / "testbed")]
import analyze as A  # noqa: E402
from clustered import Clustered, View, answers, as_diagnosis  # noqa: E402
from evaluate import score  # noqa: E402
from rashomon.identify import class_of  # noqa: E402
from rashomon.shared import consolidate, direct_evidence, remainder_score  # noqa: E402



CACHE = ROOT / "data/revision/cluster3.pkl"


def prepare(data, cache, jobs):
    """Evidence graphs of all windows with the frozen code of the run; reading the raw logs takes most of the time."""
    global _CTX
    paths = sorted(glob.glob(f"{data}/windows/w*.json.gz"))
    with ProcessPoolExecutor(jobs) as pool:
        head = list(pool.map(family, paths, chunksize=4))
        calib = list(pool.map(as_window, [p for p, h in zip(paths, head) if h == "calib"]))
        cal = A.Cal(calib)
        ref = calib[0].rec
        vocab, app_of, node_of = A.vocabulary(cal, ref["short"], ref["pods"], pairs=True)
    _CTX = (cal, vocab, A.blame_map(vocab, app_of, node_of))
    with ProcessPoolExecutor(jobs) as pool:  # forked after _CTX is set
        rows = [r for r in pool.map(graph, [p for p, h in zip(paths, head) if h not in ("calib", None)], chunksize=2)]
    pickle.dump(rows, open(cache, "wb"))
    return rows


def family(p):
    rec = A.load(p)
    return None if rec.get("error") and rec["t1"] - rec["t0"] < 1 else rec["family"]


def as_window(p):
    return A.Window(A.load(p))


def graph(p):
    cal, vocab, blame = _CTX
    rec = A.load(p)
    w = A.Window(rec)
    d = A.build_design(w, cal, vocab, pairs=True)
    r = dict(id=rec["id"], family=rec["family"], split=rec["split"], truth=rec["truth"], blame=blame, variant_classes={}, variant_unexplained={})
    r["truth_instances"] = sorted({x for l in rec["truth"] for x in blame.get(l, [l.split(".")[0]])})
    r["classes"] = {l: "|".join(sorted(c)) for l, c in class_of(d).items()}
    r["d"], r["reach"], r["shared"] = d, dict(A.reach_map(d, w)), A.shared_loci(d)
    return r


def views(d):
    t1, t3 = View.time(d.nb, d.kb, 1, min_clusters=8), View.time(d.nb, d.kb, 3, min_clusters=8)
    return {"time": [t1], "corrected": [t1, t3]}


def one(r):
    d = r["d"]
    V = views(d)
    flat = lambda fs: sorted({x for f in fs for x in f})
    out = {}
    for (name, g, tag), said in answers(d, V).items():
        vs = V.get(tag, [])
        dg = as_diagnosis(d, vs, flat(said)) if name != "Rashomon" else Clustered(vs, max_faults=30).diagnose(d)
        done = consolidate(direct_evidence(dg, d, 0.01), d, r["shared"], alpha=0.01, reach=r["reach"])
        out[name, g, tag, "plain"] = flat(said)
        out[name, g, tag, "later steps"] = flat(f.loci for f in done.findings)
    r["outputs"] = {k: dict(kind="fixed", level="locus", value=x) for k, x in out.items()}
    fault, res = r["family"] != "healthy", {}
    for k in out:
        s = score({**r, "variant_unexplained": {}}, k, None) if out[k] else {}
        # exact: the right pods and nothing else; right: the fault itself and nothing else (Table "exact fault")
        res[k] = (s.get("inst_exact", False), s.get("locus_exact", False), len(out[k]))
    return [dict(id=r["id"], part=r["family"], fault=fault, counts=True, res=res)]


def jobs(split):
    """Development: the 30 healthy windows and 13 faults set aside for tuning during the run."""
    return [r for r in pickle.load(open(CACHE, "rb")) if (r["split"] == "test") == (split == "test")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True), ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    prepare(a.data, CACHE, a.jobs)


_CTX = None
if __name__ == "__main__":
    main()
