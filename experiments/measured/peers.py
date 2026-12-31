"""TraceRCA and MicroRank, in the code that ships with the RCAEval benchmark, on the same traces.

Both rank operations by suspicion and get the time of the injection.  They cannot say that nothing is wrong.

    python experiments/measured/peers.py --package <folder with RCAEval/> --split test --out data/revision/peers_test.csv
"""

import argparse
import contextlib
import csv
import io
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/measured")]
NAMES = ("tracerca", "microrank")


def one(job):
    package, case, t0 = job
    sys.path.insert(0, package)
    warnings.filterwarnings("ignore")
    pd.options.mode.chained_assignment = None
    import importlib

    truth, out = case.split("_")[1], []
    t = pd.read_parquet(ROOT / "data/revision/rca" / case / "traces.parquet", columns=["traceID", "spanID", "parentSpanID", "serviceName", "methodName", "operationName", "startTime", "duration"])
    t = t.dropna(subset=["startTime", "duration"]).astype({"startTime": "int64", "duration": "float64"})
    t["methodName"], t["serviceName"] = t.methodName.astype(object), t.serviceName.replace("frontendservice", "frontend")
    # six minutes after the injection, as for every other method; both fail on an operation that only appears after it
    t = t[t.startTime < (t0 + 360) * 10**6]
    op = t.serviceName + "_" + t.methodName.fillna(t.operationName)
    t = t[op.isin(op[t.startTime + t.duration < t0 * 10**6].unique())]
    for name in NAMES:
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                ranks = getattr(importlib.import_module(f"RCAEval.e2e.{name}"), name)(t.copy(), inject_time=t0 * 10**6)["ranks"]
            services = list(dict.fromkeys(r.split("_")[0] for r in ranks))
            out.append((case, name, services.index(truth) + 1 if truth in services else 0, len(services), ""))
        except Exception as e:  # noqa: BLE001 - a crash counts as no answer and is reported
            out.append((case, name, 0, 0, repr(e)[:80]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--package", required=True), ap.add_argument("--split", choices=("dev", "test"), required=True)
    ap.add_argument("--out", type=Path, required=True), ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    import rca

    when = pd.read_parquet(ROOT / "data/revision/rca/cases.parquet").set_index("case").inject_time
    with ProcessPoolExecutor(a.jobs) as pool:
        rows = [r for x in pool.map(one, [(a.package, f.stem, int(when[f.stem])) for f in rca.files(a.split)]) for r in x]
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "method", "rank", "ranked", "error"]), w.writerows(rows)
    d = pd.DataFrame(rows, columns=["case", "method", "rank", "ranked", "error"])
    d["part"] = d.case.str.split("_").str[0]
    print(d.groupby(["method", "part"])["rank"].agg(cases="size", top1=lambda r: (r == 1).sum(), top3=lambda r: r.between(1, 3).sum()).to_string())
    print(d[d.error != ""].groupby(["method", "error"]).size().to_string())


if __name__ == "__main__":
    main()
