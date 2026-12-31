"""Drive the real-cluster experiment: calibration windows, then healthy and fault windows in random order.

For every window this records the raw evidence: all sidecar access-log entries (both sides of every
call), kubelet probe failures from the kubelet journal, pod metadata, and the injected fault with its
ground-truth locus.  Evidence building and inference happen offline (testbed/analyze.py), so the
analysis can be changed without re-running the cluster.

    python testbed/run.py --out /data/real --calib 20 --healthy 30 --per-family 10 --train-per-family 1
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import faults as FX  # noqa: E402

WINDOW = 30.0


# ------------------------------------------------------------------ log streaming
class Streams:
    """kubectl logs -f for every sidecar into one file per pod; read incrementally."""

    def __init__(self, root):
        self.root = os.path.join(root, "stream")
        os.makedirs(self.root, exist_ok=True)
        self.procs, self.offsets = {}, {}

    def ensure(self, pods):
        for name, p in pods.items():
            if p["app"] is None or name.startswith("gf-hog"):
                continue
            pr = self.procs.get(name)
            if pr is not None and pr.poll() is None:
                continue
            path = os.path.join(self.root, f"{name}.log")
            fh = open(path, "ab")
            self.procs[name] = subprocess.Popen(
                ["kubectl", "-n", FX.NS, "logs", "-f", "--since=5s", "-c", "istio-proxy", name],
                stdout=fh, stderr=subprocess.DEVNULL)
            self.offsets.setdefault(name, os.path.getsize(path))

    def read(self, t0, t1):
        out = {}
        for name in list(self.procs):
            path = os.path.join(self.root, f"{name}.log")
            with open(path, "rb") as fh:
                fh.seek(self.offsets.get(name, 0))
                data = fh.read()
                self.offsets[name] = fh.tell()
            rows = []
            for line in data.splitlines():
                if not line.startswith(b"{"):
                    continue
                try:
                    e = json.loads(line)
                    t = float(e["t"])
                except Exception:
                    continue
                if t0 - 2 <= t <= t1 + 2:
                    tp = e.get("tp") or ""
                    parts = tp.split("-") if isinstance(tp, str) else []
                    rows.append([t, e.get("d"), e.get("c"), e.get("g"), e.get("f"), e.get("p"), e.get("uc"),
                                 e.get("uh"), e.get("rid"), parts[1] if len(parts) >= 3 else None, e.get("ut"),
                                 e.get("rq"), e.get("rs"), e.get("tx"), e.get("at")])
            out[name] = rows
        return out

    def close(self):
        for p in self.procs.values():
            p.terminate()


PROBE_RE = re.compile(r'"Probe failed" probeType="(\w+)" pod="ob/([^"]+)"')


DIED_RE = re.compile(r'"SyncLoop \(PLEG\): event for pod" pod="ob/([^"]+)" event=\{.*"Type":"ContainerDied"')


def probe_failures(t0, t1):
    """Kubelet journal of every node: failed probes [t, type, pod] and container deaths [t, pod]."""
    out, died = [], []
    for node in FX.NODES:
        txt = FX.sh(f"docker exec {node} journalctl -u kubelet --since @{int(t0)} --until @{int(math.ceil(t1))} "
                    f"--no-pager -o short-unix", check=False)
        for line in txt.splitlines():
            m = PROBE_RE.search(line)
            if m:
                try:
                    ts = float(line.split()[0])
                except ValueError:
                    continue
                if t0 <= ts <= t1:
                    out.append([ts, m.group(1), m.group(2)])
            m = DIED_RE.search(line)
            if m and not m.group(1).startswith("gf-"):
                ts = float(line.split()[0])
                if t0 <= ts <= t1:
                    died.append([ts, m.group(1)])
    return out, died


# ------------------------------------------------------------------ fault generation
def short_names(pods):
    """Stable short names: <app>-<i> by sorted pod name (pods do not change during a run)."""
    by = {}
    for n, p in sorted(pods.items()):
        if p["app"] and not n.startswith("gf-"):
            by.setdefault(p["app"], []).append(n)
    m = {}
    for app, names in by.items():
        base = "lg" if app == "loadgen" else app
        for i, n in enumerate(sorted(names)):
            m[n] = f"{base}-{i}"
    return m


def logu(rng, a, b):
    return float(math.exp(rng.uniform(math.log(a), math.log(b))))


def make_fault(family, rng, pods, short, fid):
    by_app = {}
    for n, p in pods.items():
        if p["app"] and n in short:
            by_app.setdefault(p["app"], []).append(n)
    svcs = [s for s in FX.METHODS]
    if family == "ep_5xx":
        s = rng.choice(svcs); x = rng.choice(by_app[s]); m = rng.choice(FX.METHODS[s]); p = logu(rng, 0.03, 0.3)
        f = FX.EnvoyInbound(fid, pod=x, service=s, method=m, abort=p, family=family)
        f.locus, f.meta = f"{short[x]}.ep:{m}", dict(pod=x, method=m, abort=p)
    elif family == "srv_5xx":
        s = rng.choice(svcs + ["frontend"]); x = rng.choice(by_app[s]); p = logu(rng, 0.03, 0.3)
        f = FX.EnvoyInbound(fid, pod=x, service=s, abort=p, family=family)
        f.locus, f.meta = f"{short[x]}.srv", dict(pod=x, abort=p)
    elif family == "srv_slow":
        s = rng.choice(svcs + ["frontend"]); x = rng.choice(by_app[s])
        p, dl = rng.uniform(0.1, 0.5), rng.uniform(0.2, 0.8)
        f = FX.EnvoyInbound(fid, pod=x, service=s, delay=p, delay_s=dl, family=family)
        f.locus, f.meta = f"{short[x]}.srv", dict(pod=x, delay_pct=p, delay_s=dl)
    elif family == "cpu_throttle":
        # a limit only hurts below what the pod uses: draw it relative to the measured use.  (The first run drew
        # absolute limits, 25-80 mCPU, and 7 of its 12 throttled pods never needed that much: no fault at all.)
        for _ in range(20):
            s = rng.choice(svcs + ["frontend"]); x = rng.choice(by_app[s])
            use = FX.cpu_usage_m(pods[x]["node"], pods[x]["uid"])
            lim = int(use * rng.uniform(0.4, 0.8))
            if lim >= 10:  # Kubernetes' smallest CPU limit step that the kernel enforces reliably
                break
        f = FX.CpuThrottle(fid, x, max(lim, 10))
        f.locus, f.meta = f"{short[x]}.srv", dict(pod=x, limit_m=max(lim, 10), use_m=round(use, 1))
    elif family == "crash":
        s = rng.choice(svcs + ["frontend"]); x = rng.choice(by_app[s])
        f = FX.Crash(fid, x, pods[x]["node"], pods[x]["uid"])
        f.locus, f.meta = f"{short[x]}.proc", dict(pod=x)
    elif family == "client_fault":
        s = rng.choice(FX.CALLERS); a = rng.choice(by_app[s]); p = logu(rng, 0.03, 0.3)
        f = FX.EnvoyOutbound(fid, a, p, http=False, family=family)
        f.locus, f.meta = f"{short[a]}.cli", dict(pod=a, abort=p)
    elif family == "observer_fault":
        a = rng.choice(by_app["loadgen"]); p = logu(rng, 0.03, 0.3)
        f = FX.EnvoyOutbound(fid, a, p, http=True, family=family)
        f.locus, f.meta = f"{short[a]}.cli", dict(pod=a, abort=p)
    elif family == "edge_fault":
        src, dst = rng.choice(FX.EDGES); p = logu(rng, 0.03, 0.3)
        f = FX.EdgeFault(fid, src, dst, p)
        f.locus, f.meta = f"edge:{src}->{dst}", dict(src=src, dst=dst, abort=p)
    elif family == "pair_fault":
        src, dst = rng.choice(FX.EDGES + [("loadgen", "frontend")] * 3)
        a = rng.choice(by_app[src]); b = rng.choice(by_app[dst]); pr = rng.uniform(0.03, 0.15)
        f = FX.PairDrop(fid, a, pods[a]["node"], pods[a]["uid"], pods[b]["ip"], pr)
        f.locus, f.meta = f"pair:{short[a]}->{short[b]}", dict(src=a, dst=b, drop=pr)
    elif family == "nic_loss":
        n = rng.choice(FX.NODES); loss = rng.uniform(0.01, 0.05)
        f = FX.NicLoss(fid, n, loss)
        f.locus, f.meta = f"nic:{FX.node_alias(n)}", dict(node=n, loss=loss)
    elif family == "host_cpu":
        n = rng.choice(FX.NODES); k = rng.randint(6, 12)
        f = FX.HostCpu(fid, n, k)
        f.locus, f.meta = f"host:{FX.node_alias(n)}.cpu", dict(node=n, spinners=k)
    elif family == "bad_deploy":
        s = rng.choice(svcs); m = rng.choice(FX.METHODS[s]); p = logu(rng, 0.03, 0.3)
        f = FX.EnvoyInbound(fid, service=s, method=m, abort=p, family=family)
        f.locus, f.meta = f"svc:{s}.ep:{m}", dict(service=s, method=m, abort=p)
    else:
        raise ValueError(family)
    f.family = family
    return f


SINGLE = ["ep_5xx", "srv_5xx", "srv_slow", "cpu_throttle", "crash", "client_fault", "observer_fault", "edge_fault",
          "pair_fault", "nic_loss", "host_cpu", "bad_deploy"]
MULTI_POOL = ["ep_5xx", "srv_5xx", "srv_slow", "client_fault", "pair_fault", "nic_loss", "cpu_throttle"]


def make_faults(family, rng, pods, short, wid):
    if family == "healthy" or family == "calib":
        return []
    if family == "multi_2":
        while True:
            fs = [make_fault(fam, rng, pods, short, f"{wid}x{i}") for i, fam in enumerate(rng.sample(MULTI_POOL, 2))]
            inst = [set(re.findall(r"[a-z]+-\d+", f.locus)) | {f.locus} for f in fs]
            if not (inst[0] & inst[1]):
                return fs
    return [make_fault(family, rng, pods, short, str(wid))]


# ------------------------------------------------------------------ one window
def wait_ready(timeout=120):
    t = time.time()
    while time.time() - t < timeout:
        ps = FX.pods()
        bad = [n for n, p in ps.items() if p["app"] and not n.startswith("gf-") and not p["ready"]]
        if not bad:
            return True
        time.sleep(2)
    return False


def run_window(job, streams, out_dir, rng):
    pods = FX.pods()
    streams.ensure(pods)
    short = job["short"]
    fs = make_faults(job["family"], rng, pods, short, job["id"])
    rec = dict(id=job["id"], family=job["family"], split=job["split"], truth=[f.locus for f in fs],
               faults=[dict(family=f.family, locus=f.locus, **f.meta) for f in fs], short=short)
    err = None
    try:
        for f in fs:
            f.inject()
        time.sleep(2.0 if job["family"] == "crash" else 6.0)
        t0 = time.time()
        while time.time() < t0 + WINDOW:
            for f in fs:
                f.tick(time.time() - t0)
            time.sleep(max(0.0, min(1.0, t0 + WINDOW - time.time())))
        t1 = t0 + WINDOW
    except Exception as e:  # keep going; the window is marked
        err = repr(e)
        t0 = t1 = time.time()
    finally:
        for f in fs:
            try:
                f.stop()
            except Exception as e:
                err = (err or "") + f" stop:{e!r}"
    time.sleep(3.0)
    rec.update(t0=t0, t1=t1, error=err, faults=[dict(family=f.family, locus=f.locus, **f.meta) for f in fs])
    rec["logs"] = streams.read(t0, t1)
    rec["probe_failures"], rec["container_deaths"] = probe_failures(t0, t1)
    after = FX.pods()
    rec["pods"] = pods
    rec["restarts"] = {n: after[n]["restarts"] - pods[n]["restarts"] for n in pods if n in after}
    path = os.path.join(out_dir, f"w{job['id']:04d}.json.gz")
    with gzip.open(path + ".part", "wt") as fh:
        json.dump(rec, fh)
    os.replace(path + ".part", path)  # a file with the final name is always complete
    # recovery before the next window
    if fs:
        time.sleep(8.0)
        wait_ready(180)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/data/real")
    ap.add_argument("--calib", type=int, default=20)
    ap.add_argument("--healthy", type=int, default=30, help="healthy windows per split (cal and test)")
    ap.add_argument("--healthy-test", type=int, default=0, help="healthy test windows, if different from --healthy")
    ap.add_argument("--per-family", type=int, default=10)
    ap.add_argument("--train-per-family", type=int, default=1)
    ap.add_argument("--families", default=",".join(SINGLE + ["multi_2"]))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--start-id", type=int, default=0)
    a = ap.parse_args()
    out_dir = os.path.join(a.out, "windows")
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(a.seed)
    pods = FX.pods()
    short = short_names(pods)
    with open(os.path.join(a.out, "short_names.json"), "w") as fh:
        json.dump(short, fh, indent=1)
    jobs = []
    jid = a.start_id
    for _ in range(a.calib):
        jobs.append(dict(id=jid, family="calib", split="calib")); jid += 1
    rest = []
    for split in ("cal", "test"):
        n = a.healthy_test if split == "test" and a.healthy_test else a.healthy
        rest += [dict(family="healthy", split=split) for _ in range(n)]
    for fam in a.families.split(","):
        rest += [dict(family=fam, split="train") for _ in range(a.train_per_family)]
        rest += [dict(family=fam, split="test") for _ in range(a.per_family)]
    rng.shuffle(rest)
    for j in rest:
        j["id"] = jid; jid += 1
    jobs += rest
    streams = Streams(a.out)
    streams.ensure(pods)
    time.sleep(5)
    streams.read(0, 0)  # discard backlog
    t_start = time.time()
    for i, job in enumerate(jobs):
        job["short"] = short
        if os.path.exists(os.path.join(out_dir, f"w{job['id']:04d}.json.gz")):
            continue
        # one generator per window: a restarted run draws the same faults for the windows that are left
        rec = run_window(job, streams, out_dir, random.Random(f"{a.seed}:{job['id']}"))
        n = sum(len(v) for v in rec["logs"].values())
        print(f"[{i + 1}/{len(jobs)}] w{job['id']:04d} {job['family']:<14} {job['split']:<5} truth={rec['truth']} "
              f"entries={n} probes_failed={len(rec['probe_failures'])} deaths={len(rec['container_deaths'])} "
              f"err={rec['error']} "
              f"elapsed={time.time() - t_start:.0f}s", flush=True)
    streams.close()


if __name__ == "__main__":
    main()
