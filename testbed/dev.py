"""Quick scoring of the full pipeline on development windows (never on a confirmation run's test windows).

    python testbed/dev.py --data /data/real --log /data/real.log                       # all windows of a finished dev run
    python testbed/dev.py --data /data/real2 --log /data/real2.log --splits train,cal  # tune-safe subset only
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import defaultdict
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze as AZ  # noqa: E402
from rashomon.identify import class_of  # noqa: E402

G = {}


def _win(p):
    return AZ.Window(AZ.load(p))


def _one(p):
    rec = AZ.load(p)
    w = AZ.Window(rec)
    d = AZ.build_design(w, G["cal"], G["vocab"], pairs=True)
    dg, _ = AZ.diagnose(d, w, alpha=G["alpha"])
    inst = lambda L: {x for l in L for x in G["blame"].get(l, [l.split(".")[0]])}  # noqa: E731
    cm = class_of(d)
    key = lambda l: tuple(sorted(cm.get(l, {l})))  # noqa: E731
    fl = dg.flagged()
    truth = rec["truth"]
    return dict(id=os.path.basename(p)[:5], family=rec["family"], split=rec["split"], truth=truth,
                faults=[{k: (round(v, 3) if isinstance(v, float) else v) for k, v in f.items()
                         if k in ("abort", "drop", "loss", "limit_m", "use_m", "delay_pct", "spinners")}
                        for f in rec["faults"]],
                alarm=bool(dg.findings or dg.unexplained), exact=bool(fl) and inst(fl) == inst(truth),
                locus={key(l) for l in fl} == {key(l) for l in truth},
                found=[(f.primary, round(float(f.intensity), 3), len(f.components)) for f in dg.findings],
                unexplained=[(str(u["label"]), u["bad"], int(u["n"])) for u in dg.unexplained[:4]])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/data/real")
    ap.add_argument("--log", default="/data/real.log")
    ap.add_argument("--splits", default="train,cal,test")
    ap.add_argument("--alpha", type=float, default=0.01)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    calib, dev = [], []
    for line in open(a.log):
        m = re.match(r"\[\d+/\d+\] (w\d+) (\S+)\s+(\S+)", line)
        if m:
            p = os.path.join(a.data, "windows", m[1] + ".json.gz")
            (calib if m[3] == "calib" else dev if m[3] in a.splits.split(",") else []).append(p)
    with Pool(a.workers) as pool:
        wins = pool.map(_win, calib)
    cal = AZ.Cal(wins)
    vocab, app_of, node_of = AZ.vocabulary(cal, wins[0].rec["short"], wins[0].rec["pods"], pairs=True)
    G.update(cal=cal, vocab=vocab, blame=AZ.blame_map(vocab, app_of, node_of), alpha=a.alpha)
    print("tau_net", cal.tau_net, "p_death", cal.p_death, "loci", len(vocab), "windows", len(dev))
    del wins
    st = defaultdict(lambda: [0, 0, 0, 0])
    with Pool(a.workers) as pool:
        for r in pool.imap(_one, dev):
            s = st[r["family"]]
            s[0] += 1; s[1] += r["alarm"]; s[2] += r["exact"]; s[3] += r["locus"]
            if (r["family"] == "healthy" and r["alarm"]) or (r["family"] != "healthy" and not r["exact"]):
                print(r["id"], r["family"], r["truth"], r["faults"], "\n     ->", r["found"], "unexplained", r["unexplained"])
    print(f"{'family':15s} n alarm exact-pods exact-locus")
    for f, s in sorted(st.items()):
        print(f"{f:15s} {s}")
    F = [s for f, s in st.items() if f != "healthy"]
    n = sum(s[0] for s in F)
    print("ALL FAULTS", n, "detected %.1f%% exact pods %.1f%% exact locus %.1f%%" % tuple(
        100 * sum(s[i] for s in F) / max(n, 1) for i in (1, 2, 3)), "| healthy alarms", st["healthy"][1], "of", st["healthy"][0])


if __name__ == "__main__":
    main()
