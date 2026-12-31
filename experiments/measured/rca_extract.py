"""RCAEval traces (Online Boutique and Train Ticket, collected by others) to trials per evidence group and 5 s bin.

A trace shows for each call how long the caller waited and how long the callee worked.  This gives two kinds of trials:

* work:  a span minus the time its children covered.  Its cover is the service and the operation in that service.
* call:  what the caller waited beyond the callee's own span.  Its cover is both services and the directed pair.
         If the callee is not instrumented, all of the wait counts (`wait`), and the cover is the callee and the pair.
* path:  one request inside a service.  It is bad if it ran an operation that the calibration period never saw.

A `work`, `call` or `wait` trial is bad if it takes longer than the group's own 99th percentile in the calibration
period, if it is where an error starts, or if a callee that normally leaves a span left none.  Two windows of six minutes per case: `healthy` (second half of the normal period, calibrated on the first
half) and `fault` (from the injection, calibrated on the whole normal period).

    python experiments/measured/rca_extract.py --data data/revision/rca --out data/revision/rca_trials
"""

import argparse
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

WINDOW, BIN, Q, MIN_CAL = 360, 5, 0.99, 20
RPC, NEVER = re.compile(r"hipstershop\.(\w+)/(\w+)$"), 1e15
CLEAN = lambda s: re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\b\d+\b|\b[0-9a-f]{24,}\b", "*", s)


def spans(path):
    t = pd.read_parquet(path, columns=["traceID", "spanID", "parentSpanID", "serviceName", "operationName", "startTime", "duration", "statusCode"])
    t = t.dropna(subset=["spanID", "startTime", "duration"]).drop_duplicates(["traceID", "spanID"]).reset_index(drop=True)
    t["serviceName"] = t.serviceName.replace("frontendservice", "frontend")
    t["op"] = t.operationName.fillna("").map({o: CLEAN(o) for o in t.operationName.dropna().unique()}).fillna("")
    return t


def children(t):
    """Per span: parent row (or -1), and the time its children covered (overlapping children count once)."""
    key = pd.Series(np.arange(len(t)), index=pd.MultiIndex.from_arrays([t.traceID, t.spanID]))
    par = key.reindex(pd.MultiIndex.from_arrays([t.traceID, t.parentSpanID])).to_numpy()
    par = np.where(np.isnan(par), -1, par).astype(int)
    s, e = t.startTime.to_numpy(np.int64), (t.startTime + t.duration).to_numpy(np.int64)
    kids = np.flatnonzero(par >= 0)
    kids = kids[np.lexsort((s[kids], par[kids]))]
    p = par[kids]
    lo, hi = np.maximum(s[kids], s[p]), np.minimum(e[kids], e[p])
    first = np.r_[True, p[1:] != p[:-1]] if len(p) else np.zeros(0, bool)
    group = np.cumsum(first) - 1
    base = s[p]  # running maximum of `hi` within one parent: shift each group above the one before
    shift = group * (int((e - s).max()) + 2)
    run = np.maximum.accumulate(np.maximum(hi - base, 0) + shift) - shift if len(p) else hi
    before = np.where(first, 0, np.r_[0, run[:-1]]) if len(p) else hi
    cover = np.maximum(np.maximum(hi - base, 0) - np.maximum(before, np.maximum(lo - base, 0)), 0)
    return par, np.bincount(p, cover, len(t)) if len(p) else np.zeros(len(t))


def trials(t, first, t0):
    par, covered = children(t)
    svc, op, dur = t.serviceName.to_numpy(object), t.op.to_numpy(object), t.duration.to_numpy(float)
    err = (t.statusCode.fillna(0) != 0).to_numpy()
    n = len(t)
    has = par >= 0
    remote = np.zeros(n, bool)
    remote[has] = svc[np.flatnonzero(has)] != svc[par[has]]  # server span whose caller is another service
    kid_err = np.zeros(n, bool)
    kid_err[par[has & err]] = True
    served = np.zeros(n, bool)
    served[par[remote]] = True  # client spans with the callee's span in the trace
    names = {}
    gid, val, bad, when = [], [], [], []

    def put(rows, cover, x, wrong):
        code, uniq = pd.factorize(pd.Series(cover))
        ids = np.array([names.setdefault(u, len(names)) for u in uniq], int)
        gid.append(ids[code]), val.append(x), bad.append(wrong), when.append(t.startTime.to_numpy(np.int64)[rows] / 1e6)

    target = {o: (m.group(1).lower() if (m := RPC.search(o)) else None) for o in set(op)}
    short = {o: "/".join(m.groups()) if (m := RPC.search(o)) else o for o in set(op)}
    tgt = np.array([target[o] for o in op], object)
    at = t.startTime.to_numpy(np.int64) / 1e6
    normal = (at >= first) & (at < t0)
    # calls seen from the client: the callee is known from the operation name, or from the callee's own span
    named = np.array([x is not None for x in tgt]) & (tgt != svc)
    r = np.flatnonzero(remote & ~named[np.maximum(par, 0)])
    put(r, [f"call|{x}|{y}|{short[o]}" for x, y, o in zip(svc[par[r]], svc[r], op[r])], np.maximum(dur[par[r]] - dur[r], 0), err[par[r]] & ~err[r])
    kid = np.zeros(n)
    kid[par[remote]] = dur[remote]
    r = np.flatnonzero(named)
    key = pd.Series([f"{x}|{y}|{short[o]}" for x, y, o in zip(svc[r], tgt[r], op[r])], dtype=object)
    share = pd.Series(served[r][normal[r]].astype(float)).groupby(key[normal[r]].to_numpy()).mean()
    inst = (key.map(share).fillna(0) > 0.5).to_numpy()
    x = np.where(~inst, dur[r], np.where(served[r], np.maximum(dur[r] - kid[r], 0), NEVER))
    put(r, [("call|" if i else "wait|") + k for i, k in zip(inst, key)], x, err[r] & ~(inst & served[r] & kid_err[r]))
    r = np.flatnonzero(~served & ~named)
    put(r, [f"work|{x}||{short[o]}" for x, o in zip(svc[r], op[r])], dur[r] - covered[r], err[r] & ~kid_err[r])
    # requests inside one service that ran something new
    code = pd.factorize(t.serviceName)[0] * 1_000_000 + pd.factorize(t.op)[0]
    new = ~np.isin(code, np.unique(code[normal])) & ~normal
    up = np.where((par >= 0) & ~remote, par, np.arange(n))
    for _ in range(12):
        up = up[up]
    ran = np.zeros(n, bool)
    ran[up[new]] = True
    r = np.flatnonzero(up == np.arange(n))
    put(r, [f"path|{x}||" for x in svc[r]], np.zeros(len(r)), ran[r])
    return list(names), np.concatenate(gid), np.concatenate(val), np.concatenate(bad), np.concatenate(when)


def window(gid, val, bad, when, G, cal, win):
    """Thresholds from `cal`, then counts per group and bin in `win`; both are (start, end)."""
    c = (when >= cal[0]) & (when < cal[1])
    order = np.lexsort((val[c], gid[c]))
    g, v, m = gid[c][order], val[c][order], np.bincount(gid[c], minlength=G)
    start = np.r_[0, np.cumsum(m)[:-1]]
    pos = np.minimum(np.ceil(Q * m).astype(int), np.maximum(m, 1)) - 1
    tau = np.where(m >= MIN_CAL, v[np.minimum(start + np.maximum(pos, 0), len(v) - 1)], np.inf)
    out = {"m": m, "tau": tau}
    wrong = bad | (val > tau[gid])
    for name, (lo, hi) in (("cal", cal), ("win", win)):
        s = (when >= lo) & (when < hi)
        T = int((hi - lo) // BIN)
        at = gid[s] * T + np.minimum(((when[s] - lo) // BIN).astype(int), T - 1)
        out[name + "_n"] = np.bincount(at, minlength=G * T).reshape(G, T).astype(np.int32)
        out[name + "_k"] = np.bincount(at, wrong[s], G * T).reshape(G, T).astype(np.int32)
    return out


def one(job):
    path, out, t0 = job
    t = spans(path)
    first = max(t.startTime.min() / 1e6, t0 - 720)
    half = (first + t0) / 2
    names, gid, val, bad, when = trials(t, first, half)
    G = len(names)
    d = {f"healthy_{k}": v for k, v in window(gid, val, bad, when, G, (first, half), (half, half + min(WINDOW, t0 - half))).items()}
    names2, gid, val, bad, when = trials(t, first, t0)
    d |= {f"fault_{k}": v for k, v in window(gid, val, bad, when, len(names2), (first, t0), (t0, t0 + WINDOW)).items()}
    np.savez_compressed(out, healthy_names=np.array(names), fault_names=np.array(names2), **d)
    return f"{out.stem}: {G} groups, {len(val)} trials"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True), ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    c = pd.read_parquet(a.data / "cases.parquet")
    jobs = [(a.data / r.case / "traces.parquet", a.out / f"{r.case}.npz", int(r.inject_time)) for r in c[c.has_traces].itertuples()]
    with ProcessPoolExecutor(a.jobs) as pool:
        for i, s in enumerate(pool.map(one, [j for j in jobs if not j[1].exists()])):
            if i % 20 == 0:
                print(s, flush=True)


if __name__ == "__main__":
    main()
