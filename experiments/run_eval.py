"""Main benchmark: every detector on identical telemetry, many seeds per fault family.

Splits
  cal    healthy windows used ONLY to set equal-false-alarm thresholds of baselines
  train  a few fault windows used ONLY to pick Flock's p_bad hyperparameter
  test   healthy + fault windows on which everything is reported

Usage: python experiments/run_eval.py [--per-family 40] [--healthy 120] [--workers 15]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ALL_FAMILIES, FAMILIES, ROOT, run_scenario  # noqa: E402


def jobs(per_family: int, healthy: int, train_per_family: int, window: float, rate: float, off: int = 0,
         extra=None, families=None):
    """off shifts every seed (off = 0: development seeds; off = 10**7: untouched confirmation seeds)."""
    out = []
    jid = 0
    ex = dict(extra or {})
    for j in range(healthy):
        out.append(dict(id=jid, seed=off + 10_000 + j, family="healthy", split="cal", window=window, rate=rate, **ex)); jid += 1
    for j in range(healthy):
        out.append(dict(id=jid, seed=off + 20_000 + j, family="healthy", split="test", window=window, rate=rate, **ex)); jid += 1
    for fi, fam in enumerate(families or FAMILIES):
        for j in range(train_per_family):
            out.append(dict(id=jid, seed=off + 200_000 + fi * 1000 + j, family=fam, split="train", window=window,
                            rate=rate, **ex)); jid += 1
        for j in range(per_family):
            out.append(dict(id=jid, seed=off + 300_000 + fi * 1000 + j, family=fam, split="test", window=window,
                            rate=rate, **ex)); jid += 1
    return out


def safe_run(job):
    try:
        return run_scenario(job)
    except Exception as e:  # keep the sweep going; failures are reported
        import traceback
        return dict(id=job["id"], error=f"{e!r}", tb=traceback.format_exc(), job=job)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-family", type=int, default=40)
    ap.add_argument("--healthy", type=int, default=120)
    ap.add_argument("--train-per-family", type=int, default=6)
    ap.add_argument("--window", type=float, default=30.0)
    ap.add_argument("--rate", type=float, default=200.0)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "eval_records.jsonl"))
    ap.add_argument("--retry-errors", action="store_true", help="re-run only failed jobs in --out, in place")
    ap.add_argument("--seed-offset", type=int, default=0, help="10000000 = confirmation seeds never used in development")
    ap.add_argument("--engine", default="", help="engine overrides, e.g. gc_rate=0.2,gc_max_ms=1500")
    ap.add_argument("--probes-file", default="", help="JSON list of synthetic probes to run (1/s each)")
    ap.add_argument("--families", default="", help="comma list (default: all in-vocabulary families); "
                                                   "may include out-of-vocabulary ones, e.g. pair_fault")
    ap.add_argument("--cal-mult", type=float, default=0.0,
                    help="baseline calibration history = max(120 s, cal_mult x window); 0 = always 120 s")
    ap.add_argument("--bin-s", type=float, default=1.0, help="time-bin width (s) for the cluster-robust dispersion")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    if a.retry_errors:
        with open(a.out, encoding="utf-8") as fh:
            recs = [json.loads(l) for l in fh]
        good = [r for r in recs if "error" not in r]
        todo = [r["job"] for r in recs if "error" in r]
        print(f"retrying {len(todo)} failed jobs with {a.workers} workers", flush=True)
        with Pool(a.workers) as pool:
            redo = list(pool.imap_unordered(safe_run, todo, chunksize=1))
        bad = [r for r in redo if "error" in r]
        with open(a.out, "w", encoding="utf-8") as fh:
            for r in good + redo:
                fh.write(json.dumps(r) + "\n")
        print(f"done: {len(redo) - len(bad)} recovered, {len(bad)} still failing")
        return
    eng = {kv.split("=")[0]: float(kv.split("=")[1]) for kv in a.engine.split(",") if kv}
    fams = [f for f in a.families.split(",") if f] or None
    for f in fams or []:
        if f not in ALL_FAMILIES:
            raise SystemExit(f"unknown family {f}; known: {sorted(ALL_FAMILIES)}")
    extra = {}
    if eng:
        extra["engine_kw"] = eng
    if a.bin_s != 1.0:
        extra["bin_s"] = a.bin_s
    if a.cal_mult:
        extra["cal_mult"] = a.cal_mult
    if a.probes_file:
        with open(a.probes_file, encoding="utf-8") as fh:
            extra["probes"] = json.load(fh)
    js = jobs(a.per_family, a.healthy, a.train_per_family, a.window, a.rate, a.seed_offset,
              extra=extra or None, families=fams)
    t0 = time.time()
    n_err = 0
    with open(a.out, "w", encoding="utf-8") as fh, Pool(a.workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(safe_run, js, chunksize=2), 1):
            if "error" in rec:
                n_err += 1
                print("ERROR", rec["job"], rec["error"], rec["tb"][-800:], flush=True)
            fh.write(json.dumps(rec) + "\n")
            if i % 50 == 0 or i == len(js):
                print(f"{i}/{len(js)} done, {time.time() - t0:.0f}s elapsed, {n_err} errors", flush=True)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
