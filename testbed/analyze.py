"""Offline analysis of the real-cluster windows: access logs -> evidence graph -> every detector.

Tests (the same definitions as the simulator's mesh mode, built from real Envoy access logs):

  server test     one inbound log entry at callee X for endpoint e.  Bad if X answered with an error
                  that no failed child call explains (children = X's outbound entries with the same
                  W3C trace id), or if X's self time (duration minus child durations) exceeds tau_self.
                  An error explained by a failed child is censored (that blame goes to the child).
  transport test  one outbound entry at caller A, joined to the callee's inbound entry by x-request-id.
                  Bad if the call failed but the callee did not report the failure, or if the transport
                  time (outbound minus inbound duration) exceeds tau_net.  A call that failed before an
                  upstream pod was chosen is a test whose cover has no callee-side loci.
  probe test      kubelet readiness / liveness probes (one test per period), failures from the kubelet
                  journal.  Cover {X.health, X.proc}.

Baselines beta and thresholds tau come from the calibration windows only.

    python testbed/analyze.py --data /data/real --out results/real
"""

from __future__ import annotations

import argparse
import bisect
import functools
import glob
import gzip
import json
import os
import sys
import time
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rashomon import Evidence, Rashomon  # noqa: E402
from rashomon import baselines as B  # noqa: E402
from rashomon.identify import class_of  # noqa: E402
from rashomon.shared import consolidate, direct_evidence, remainder_score  # noqa: E402
from faults import CALLERS, NODE_ALIAS  # noqa: E402

T_IDX, D, C, G, F, P, UC, UH, RID, TR, UT, RQ, RS, TX = range(14)
NB = 30
TAU_MULT = 8.0
OK_GRPC = (0, 3, 5)  # OK, INVALID_ARGUMENT, NOT_FOUND are the caller's problem, not a failure


def load(path):
    with gzip.open(path, "rt") as fh:
        return json.load(fh)


def ep_of(path, inbound_app):
    if not path or path == "-":
        return None
    if path.startswith("/hipstershop.") or path.startswith("/grpc."):
        return path.rsplit("/", 1)[-1]
    p = path.split("?")[0]
    if p == "/":
        return "home"
    if p.startswith("/product/"):
        return "product"
    if p in ("/cart", "/cart/checkout", "/setCurrency", "/cart/empty", "/logout"):
        return p.strip("/").replace("/", "_")
    return "other"


def is_err(e):
    c, g = e[C], e[G]
    code = c if isinstance(c, (int, float)) else 0
    if code >= 500 or code == 0:
        return True
    return isinstance(g, (int, float)) and int(g) not in OK_GRPC


def cancelled(e):
    """The caller hung up (Envoy flags DC, DR), e.g. its deadline passed.  That is no error of the server: what
    counts is how long the server held the request, which the slowness test and the transport test both see."""
    return any(f in ("DC", "DR") for f in str(e[F] or "").split(","))


def srv_err(e):
    return is_err(e) and not cancelled(e)


def app_ms(e):
    """Time the local app took: request fully received -> last response byte handed to the kernel (Envoy DURATION
    minus REQUEST_DURATION).  Waiting for request bytes is network time.  Streaming the response is the app's
    time as long as responses fit in the socket buffers, which they do here (< 100 kB): the kernel then accepts
    them at once whatever the network does, and a slow stream means a slow app."""
    if isinstance(e[RQ], (int, float)):
        return max(0.0, float(e[D] or 0.0) - float(e[RQ]))
    return float(e[D] or 0.0)


def skip_path(p):
    return (not p) or p == "-" or "opentelemetry" in p or "grpc.health" in p


def tau(x):
    x = np.asarray([v for v in x if v is not None and np.isfinite(v)], dtype=float)
    if len(x) < 20:
        return np.inf
    return float(max(TAU_MULT * np.median(x), np.percentile(x, 99), 5.0))


def rate(k, n):
    return float((k + 0.5) / (n + 1.0))


# ------------------------------------------------------------------ per-window parsing
class Window:
    def __init__(self, rec):
        self.rec = rec
        self.t0, self.t1 = rec["t0"], rec["t1"]
        self.pods = rec["pods"]
        self.short = rec["short"]
        self.ip2pod = {p["ip"]: n for n, p in self.pods.items() if p.get("ip")}
        self.node = {self.short[n]: NODE_ALIAS.get(p["node"], p["node"]) for n, p in self.pods.items() if n in self.short}
        self.app = {self.short[n]: p["app"] for n, p in self.pods.items() if n in self.short}
        self.inb, self.out = defaultdict(list), defaultdict(list)
        self.inb_rid = {}
        self.rid_att = defaultdict(list)  # x-request-id -> inbound entries (one per attempt; retries share the id)
        self.children = defaultdict(functools.partial(defaultdict, list))
        self.orphans = defaultdict(list)  # outbound calls whose trace id matches no request the pod served
        for pod, rows in rec["logs"].items():
            x = self.short.get(pod)
            if x is None:
                continue
            for e in rows:
                if skip_path(e[P]):
                    continue
                uc = e[UC] or ""
                if uc.startswith("inbound"):
                    self.inb[x].append(e)
                    if e[RID]:
                        self.inb_rid[(x, e[RID])] = e
                        self.rid_att[e[RID]].append((x, e))
                elif uc.startswith("outbound"):
                    self.out[x].append(e)
                    if e[TR]:
                        self.children[x][e[TR]].append(e)

        served = {x: {e[TR] for e in rows if e[TR]} for x, rows in self.inb.items()}
        self.propagated = defaultdict(set)
        for x, rows in self.out.items():
            if self.app[x] != "loadgen":
                lost = [e for e in rows if e[TR] not in served.get(x, ())]
                self.orphans[x] = sorted((e[T_IDX], float(e[D] or 0.0)) for e in lost)
                self.propagated[x] = self.orphan_parents(self.inb.get(x, ()), lost)
        self.deaths = defaultdict(list)
        if "container_deaths" in rec:
            for ts, pod in rec["container_deaths"]:
                if pod in self.short:
                    self.deaths[self.short[pod]].append(ts)
        else:  # older recordings: restart counts without times
            for pod, r in rec.get("restarts", {}).items():
                if pod in self.short and r > 0:
                    self.deaths[self.short[pod]] = [self.t0 + (i + 0.5) * (self.t1 - self.t0) / r for i in range(r)]

    @staticmethod
    def orphan_parents(inbound, lost):
        """Infer propagation only when one request on this pod can contain the failed call.
        Include successful requests in the ambiguity check. Envoy times have millisecond resolution."""
        failed = sorted((e[T_IDX], e[T_IDX] + (e[D] or 0) / 1000) for e in lost if srv_err(e))
        if not failed:
            return set()
        parents = defaultdict(list)
        for i, e in enumerate(inbound):
            end = e[T_IDX] + ((e[D] or 0) + 1) / 1000
            j = bisect.bisect_left(failed, (e[T_IDX],))
            while j < len(failed) and failed[j][0] <= end:
                if failed[j][1] <= end:
                    parents[j].append(i)
                j += 1
        return {ids[0] for ids in parents.values() if len(ids) == 1}

    def orphan_ms(self, x, t, dur_ms):
        """Time overlap of a request with calls of the same pod that lost their trace context.  They may or may
        not belong to this request; subtracting them only ever makes a server look less guilty."""
        calls, end = self.orphans.get(x), t + dur_ms / 1000.0
        if not calls:
            return 0.0
        s, i = 0.0, bisect.bisect_left(calls, (t - 6.0, 0.0))
        while i < len(calls) and calls[i][0] < end:
            a, d = calls[i]
            s += max(0.0, min(end, a + d / 1000.0) - max(t, a))
            i += 1
        return 1000.0 * s

    def in_window(self, e):
        return self.t0 <= e[T_IDX] < self.t1

    def tbin(self, t):
        return int(min(NB - 1, max(0, (t - self.t0) * NB / (self.t1 - self.t0))))

    def server_tests(self, cal=None):
        """Yields (x, ep, bad, t, self_ms, err, total_ms) for valid (uncensored) server tests."""
        for x, rows in self.inb.items():
            svc = self.app[x]
            for i, e in enumerate(rows):
                if not self.in_window(e):
                    continue
                ep = ep_of(e[P], svc)
                kids = self.children[x].get(e[TR], []) if e[TR] else []
                kids = [k for k in kids if e[T_IDX] - 0.005 <= k[T_IDX] <= e[T_IDX] + (e[D] or 0) / 1000.0 + 0.005]
                err = srv_err(e)
                if is_err(e) and (i in self.propagated[x] or any(is_err(k) for k in kids)):
                    continue  # censored: a failed child explains it
                d = float(e[D] or 0.0)
                self_ms = max(0.0, app_ms(e) - sum(float(k[D] or 0.0) for k in kids) - self.orphan_ms(x, e[T_IDX], d))
                bad = err
                if cal is not None:
                    bad = err or self_ms > cal.tau_self.get((svc, ep), np.inf)
                yield x, ep, bad, e[T_IDX], self_ms, err, d

    def transport_tests(self, cal=None):
        """Yields (a, b_or_None, dst_service, bad, t, net_ms, err)."""
        for a, rows in self.out.items():
            for e in rows:
                if not self.in_window(e):
                    continue
                uc = e[UC] or ""
                dst_svc = uc.split("|")[-1].split(".")[0] if "|" in uc else None
                uh = (e[UH] or "-").split(":")[0]
                bpod = self.ip2pod.get(uh)
                b = self.short.get(bpod) if bpod else None
                # A downstream disconnect at the outbound proxy is a caller
                # cancellation. A matched attempt can still supply latency.
                err = is_err(e) and not cancelled(e)
                if b is None:
                    if err and dst_svc:
                        yield a, None, dst_svc, True, e[T_IDX], None, True
                    continue
                j = self.inb_rid.get((b, e[RID]))
                if j is None:
                    if err:
                        yield a, b, self.app[b], True, e[T_IDX], None, True
                    continue
                bad_err = err and not is_err(j)  # a call the callee saw cancelled is judged by its net time below
                bad = bad_err
                t_end = e[T_IDX] + float(e[D] or 0.0) / 1000.0 + 0.005
                att = [k for y, k in self.rid_att.get(e[RID], ()) if self.app.get(y) == self.app[b]
                       and e[T_IDX] - 0.005 <= k[T_IDX] <= t_end]
                if len(att) > 1:
                    # the caller's proxy retried: its duration spans several attempts plus back-off, so it says
                    # nothing about this hop's latency; only the delivery outcome of the final attempt is a test
                    yield a, b, self.app[b], bad, e[T_IDX], None, bad_err
                    continue
                net = float(e[D] or 0.0) - app_ms(j)
                if cal is not None:
                    cls = "same" if self.node[a] == self.node[b] else "cross"
                    bad = bad_err or net > cal.tau_net.get(cls, np.inf)
                yield a, b, self.app[b], bad, e[T_IDX], net, bad_err

    def probe_tests(self):
        """Yields (x, probe_type, n_per_bin, failure_times)."""
        fails = defaultdict(list)
        for ts, typ, pod in self.rec["probe_failures"]:
            x = self.short.get(pod)
            if x is not None:
                fails[(x, typ)].append(ts)
        for pod, p in self.pods.items():
            x = self.short.get(pod)
            if x is None or p["app"] == "loadgen":
                continue
            pr = p["probes"].get("server", {})
            for key, typ in (("readinessProbe", "Readiness"), ("livenessProbe", "Liveness")):
                if key in pr:
                    per = float(pr[key] or 10)
                    yield x, typ, (self.t1 - self.t0) / per / NB, fails.get((x, typ), [])


# ------------------------------------------------------------------ calibration
class Cal:
    def __init__(self, wins):
        self_ms, net = defaultdict(list), defaultdict(list)
        for w in wins:
            for x, ep, _, _, s, err, _ in w.server_tests():
                if not err:
                    self_ms[(w.app[x], ep)].append(s)
            for a, b, _, _, _, nt, err in w.transport_tests():
                if b is not None and nt is not None and not err:
                    net["same" if w.node[a] == w.node[b] else "cross"].append(nt)
        self.tau_self = {k: tau(v) for k, v in self_ms.items()}
        self.tau_net = {k: tau(v) for k, v in net.items()}
        srv_n, srv_k, net_n, net_k, unr_k, probe_n, probe_k = (defaultdict(float) for _ in range(7))
        err_k, deaths, pod_s = defaultdict(float), 0, 0.0
        total_out = 0.0
        self.methods, self.edges, self.pairs = defaultdict(set), set(), set()
        for w in wins:
            deaths += sum(len(v) for v in w.deaths.values())
            pod_s += NB * len(w.app)
            for x, ep, bad, _, _, err, _ in w.server_tests(self):
                srv_n[(w.app[x], ep)] += 1
                srv_k[(w.app[x], ep)] += bad and not err
                err_k[(w.app[x], ep)] += err
                self.methods[w.app[x]].add(ep)
            for a, b, ds, bad, *_ in w.transport_tests(self):
                total_out += 1
                if b is None:
                    unr_k["*"] += 1
                    continue
                cls = "same" if w.node[a] == w.node[b] else "cross"
                net_n[cls] += 1
                net_k[cls] += bad
                self.edges.add((w.app[a], ds))
                self.pairs.add((a, b))
            for x, typ, nper, fl in w.probe_tests():
                probe_n[typ] += nper * NB
                probe_k[typ] += len(fl)
        self.p_srv = {k: rate(srv_k[k], srv_n[k]) for k in srv_n}
        self.p_err = {k: rate(err_k[k], srv_n[k]) for k in srv_n}
        self.p_death = rate(deaths, pod_s)
        self.p_net = {k: rate(net_k[k], net_n[k]) for k in net_n}
        self.p_unrouted = rate(unr_k["*"], total_out)
        self.p_probe = {k: rate(probe_k[k], probe_n[k]) for k in probe_n}
        self.calls = {k: srv_n[k] for k in srv_n}

    def summary(self):
        return dict(tau_self={f"{a}/{b}": v for (a, b), v in self.tau_self.items()}, tau_net=self.tau_net,
                    p_srv={f"{a}/{b}": v for (a, b), v in self.p_srv.items()}, p_net=self.p_net,
                    p_unrouted=self.p_unrouted, p_probe=self.p_probe,
                    edges=sorted(map(list, self.edges)), n_pairs=len(self.pairs))


def beta(p):
    return float(-np.log1p(-min(p, 0.999)))


# ------------------------------------------------------------------ vocabulary and evidence
def vocabulary(cal, short, pods, pairs=True):
    app_of = {short[n]: p["app"] for n, p in pods.items() if n in short}
    node_of = {short[n]: NODE_ALIAS.get(p["node"], p["node"]) for n, p in pods.items() if n in short}
    L = []
    for x in sorted(app_of):
        s = app_of[x]
        if s == "loadgen":
            L.append(f"{x}.cli")
            continue
        L += [f"{x}.ep:{e}" for e in sorted(cal.methods.get(s, ()))]
        L += [f"{x}.srv", f"{x}.proc", f"{x}.health"]
        if s in CALLERS:
            L.append(f"{x}.cli")
    for s in sorted(set(app_of.values())):
        if s == "loadgen":
            L.append("svc:loadgen.cli")
            continue
        L += [f"svc:{s}.ep:{e}" for e in sorted(cal.methods.get(s, ()))]
        if s in CALLERS:
            L.append(f"svc:{s}.cli")
    L += [f"edge:{a}->{b}" for a, b in sorted(cal.edges)]
    if pairs:
        L += [f"pair:{a}->{b}" for a, b in sorted(cal.pairs)]
    for n in sorted(set(node_of.values())):
        L += [f"host:{n}.cpu", f"nic:{n}"]
    return L, app_of, node_of


def blame_map(vocab, app_of, node_of):
    pods_of = defaultdict(set)
    for x, s in app_of.items():
        pods_of[s].add(x)
    out = {}
    for l in vocab:
        if l.startswith("svc:"):
            out[l] = sorted(pods_of[l[4:].split(".")[0]])
        elif l.startswith("edge:"):
            out[l] = sorted(pods_of[l[5:].split("->")[0]])
        elif l.startswith("pair:"):
            out[l] = sorted(l[5:].split("->"))
        elif l.startswith("host:") or l.startswith("nic:"):
            n = l.split(":")[1].split(".")[0]
            out[l] = sorted(x for x, nn in node_of.items() if nn == n)
        else:
            out[l] = [l.split(".")[0]]
    return out


def build_design(w, cal, vocab, pairs=True):
    vset = set(vocab)
    groups = {}

    def add(label, cover, b, t, bad):
        g = groups.get(label)
        if g is None:
            g = groups[label] = dict(cover=[c for c in cover if c in vset], beta=b, nb=np.zeros(NB), kb=np.zeros(NB))
        i = w.tbin(t)
        g["nb"][i] += 1
        g["kb"][i] += bad

    # one served request is two tests with the same cover: did it fail, and if not, was it slow?  They stay apart
    # because hidden network operations can make a request slow but not wrong (reach_map).
    for x, ep, bad, t, _, err, _ in w.server_tests(cal):
        s = w.app[x]
        cover = [f"{x}.ep:{ep}", f"{x}.srv", f"{x}.proc", f"svc:{s}.ep:{ep}", f"host:{w.node[x]}.cpu"]
        add(f"err:{x}/{ep}", cover, beta(cal.p_err.get((s, ep), 1e-3)), t, err)
        if not err:
            add(f"srv:{x}/{ep}", cover, beta(cal.p_srv.get((s, ep), 1e-3)), t, bad)
    for x, s in w.app.items():  # one test per second: the app container did not die (kubelet)
        if s != "loadgen" and f"{x}.proc" in vset:
            g = groups[f"alive:{x}"] = dict(cover=[f"{x}.proc"], beta=beta(cal.p_death), nb=np.ones(NB), kb=np.zeros(NB))
            for ts in w.deaths.get(x, ()):
                g["kb"][w.tbin(ts)] = 1
    for a, b, ds, bad, t, *_ in w.transport_tests(cal):
        sa = w.app[a]
        base = [f"{a}.cli", f"svc:{sa}.cli", f"edge:{sa}->{ds}", f"host:{w.node[a]}.cpu"]
        if b is None:  # failed before an upstream pod was chosen: caller-side configuration or state only
            add(f"netu:{a}->{ds}", base[:3], beta(cal.p_unrouted), t, bad)
            continue
        cover = base + [f"host:{w.node[b]}.cpu"]
        if pairs:
            cover.append(f"pair:{a}->{b}")
        cls = "same" if w.node[a] == w.node[b] else "cross"
        if cls == "cross":
            cover += [f"nic:{w.node[a]}", f"nic:{w.node[b]}"]
        add(f"net:{a}->{b}", cover, beta(cal.p_net.get(cls, 1e-3)), t, bad)
    for x, typ, nper, fl in w.probe_tests():
        g = groups.setdefault(f"probe:{x}/{typ}", dict(cover=[f"{x}.health", f"{x}.proc"],
                                                       beta=beta(cal.p_probe.get(typ, 1e-3)),
                                                       nb=np.full(NB, nper), kb=np.zeros(NB)))
        for ts in fl:
            g["kb"][w.tbin(ts)] += 1
        g["kb"] = np.minimum(g["kb"], np.maximum(g["nb"], 1))
        g["nb"] = np.maximum(g["nb"], g["kb"])
    ev = Evidence(vocab, n_bins=NB)
    for label, g in groups.items():
        if not g["cover"] or g["nb"].sum() <= 0:
            continue
        ev.add(g["cover"], float(g["nb"].sum()), float(g["kb"].sum()), g["beta"], label, nb=g["nb"], kb=g["kb"])
    return ev.build()


# ------------------------------------------------------------------ instance-level baselines on real logs
def k8s_probe(w):
    cnt = defaultdict(int)
    for x, typ, _, fl in w.probe_tests():
        cnt[x] = max(cnt[x], len(fl))
    out = {x for x, c in cnt.items() if c >= 3}
    out |= {w.short[p] for p, r in w.rec["restarts"].items() if r > 0 and p in w.short}
    return "fixed", out


def _pod_rates(w, cal):
    n, k = defaultdict(float), defaultdict(float)
    for x, rows in w.inb.items():
        s = w.app[x]
        for e in rows:
            if not w.in_window(e):
                continue
            ep = ep_of(e[P], s)
            n[x] += 1
            slow = float(e[D] or 0) > cal.tau_total.get((s, ep), np.inf)
            k[x] += is_err(e) or slow
    return n, k


def server_metrics(w, cal):
    n, k = _pod_rates(w, cal)
    return "scores", {x: float(B.one_sided_lrt(k[x], n[x], cal.p_total.get(w.app[x], 1e-3))) for x in n}


def peer_outlier(w, cal):
    n, k = _pod_rates(w, cal)
    by = defaultdict(list)
    for x in n:
        by[w.app[x]].append(x)
    sc = {}
    for s, xs in by.items():
        for x in xs:
            pn = sum(n[y] for y in xs if y != x)
            pk = sum(k[y] for y in xs if y != x)
            sc[x] = float(B.one_sided_lrt(k[x], n[x], rate(pk, pn))) if pn > 0 else 0.0
    return "scores", sc


def envoy_outlier(w, consecutive=5):
    seq = defaultdict(list)
    for a, rows in w.out.items():
        for e in rows:
            if not w.in_window(e):
                continue
            bp = w.ip2pod.get((e[UH] or "-").split(":")[0])
            if bp and bp in w.short:
                code = e[C] if isinstance(e[C], (int, float)) else 0
                seq[w.short[bp]].append((e[T_IDX], code >= 500 or code == 0 or is_err(e)))
    out = set()
    for b, s in seq.items():
        run = 0
        for _, bad in sorted(s):
            run = run + 1 if bad else 0
            if run >= consecutive:
                out.add(b)
                break
    return "fixed", out


PANORAMA_GRID = [0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3]


def panorama(w, cal):
    obs = defaultdict(lambda: [0, 0])
    for a, b, ds, bad, t, net, err in w.transport_tests(cal):
        if b is None:
            continue
        o = obs[(a, b)]
        o[0] += 1
    # an observer's evidence about subject b = its calls to b that failed or were slow (any cause)
    for a, rows in w.out.items():
        for e in rows:
            if not w.in_window(e):
                continue
            bp = w.ip2pod.get((e[UH] or "-").split(":")[0])
            if bp and bp in w.short:
                b = w.short[bp]
                s = w.app[b]
                slow = float(e[D] or 0) > cal.tau_total_out.get(s, np.inf)
                obs[(a, b)][1] += is_err(e) or slow
    out = []
    for h in PANORAMA_GRID:
        votes = defaultdict(lambda: [0, 0])
        for (a, b), (n, k) in obs.items():
            if n >= 5:
                votes[b][0] += 1
                votes[b][1] += (k / n) > h
        out.append((h, {b for b, (m, neg) in votes.items() if m > 0 and neg > m / 2}))
    return "grid", out


def add_total_thresholds(cal, wins):
    tot, tot_out, pn, pk = defaultdict(list), defaultdict(list), defaultdict(float), defaultdict(float)
    for w in wins:
        for x, rows in w.inb.items():
            s = w.app[x]
            for e in rows:
                if w.in_window(e) and not is_err(e):
                    tot[(s, ep_of(e[P], s))].append(float(e[D] or 0))
        for a, rows in w.out.items():
            for e in rows:
                bp = w.ip2pod.get((e[UH] or "-").split(":")[0])
                if w.in_window(e) and bp in w.short and not is_err(e):
                    tot_out[w.app[w.short[bp]]].append(float(e[D] or 0))
    cal.tau_total = {k: tau(v) for k, v in tot.items()}
    cal.tau_total_out = {k: tau(v) for k, v in tot_out.items()}
    for w in wins:
        n, k = _pod_rates(w, cal)
        for x in n:
            pn[w.app[x]] += n[x]
            pk[w.app[x]] += k[x]
    cal.p_total = {s: rate(pk[s], pn[s]) for s in pn}


# ------------------------------------------------------------------ records
ALPHA_GRID = (1e-8, 1e-6, 1e-4, 1e-3, 1e-2, 5e-2)
UNEXPLAINED = "__unexplained__"


def user_impact(w):
    n = k = 0
    lat = []
    for a, rows in w.out.items():
        if w.app.get(a) != "loadgen":
            continue
        for e in rows:
            if w.in_window(e):
                n += 1
                k += is_err(e) or float(e[D] or 0) > 1000.0
                lat.append(float(e[D] or 0))
    return dict(error_rate=None, slo_violation=k / n if n else 0.0, p99_ms=float(np.percentile(lat, 99)) if lat else 0.0)


def shared_loci(design):
    return [l for l in design.loci if l.startswith(("host:", "nic:")) or l.endswith((".srv", ".proc"))]


# dependencies the mesh cannot see into (raw TCP), read from the application's own configuration (REDIS_ADDR)
OPAQUE = {"cartservice": "redis-cart"}


def reach_map(design, w):
    """Groups a NIC can spoil through operations that no log line shows.

    Every pod does some: DNS lookups, untraced calls, raw TCP to a database.  They leave through the pod's own
    NIC and arrive at the NIC of the opaque dependency.  They show up only as unexplained *time* inside the
    server, so slow-request groups are reachable; error groups only for services with an opaque dependency."""
    dep_nodes = {s: {w.node[x] for x, a in w.app.items() if a == d} for s, d in OPAQUE.items()}
    out = defaultdict(set)
    for g, lab in enumerate(design.labels):
        kind, _, rest = str(lab).partition(":")
        if kind not in ("srv", "err"):
            continue
        x = rest.split("/")[0]
        far = dep_nodes.get(w.app[x], set()) - {w.node[x]}
        if kind == "srv" or far:
            out[f"nic:{w.node[x]}"].add(g)
        for n in far:
            out[f"nic:{n}"].add(g)
    return out


def diagnose(design, w, alpha=0.01, **kw):
    """The full pipeline on one window: joint inference, direct evidence, consolidation."""
    dg = direct_evidence(Rashomon(alpha=alpha, residual_alpha=alpha, **kw).diagnose(design), design, alpha)
    out, tests = consolidate(dg, design, shared_loci(design), alpha=alpha, return_tests=True, reach=reach_map(design, w))
    out.unexplained = unexplained_calls(out)
    return out, tests


def unexplained_calls(diag):
    """Drop "unexplained" entries that only restate a finding.  A `netu:` group holds the calls that failed before
    a pod was chosen, so it is all failures by construction (n = k) and its *rate* cannot be compared with a
    fitted intensity; it is unexplained only when no finding covers it."""
    named = diag.flagged()
    return [u for u in diag.unexplained if not (str(u["label"]).startswith("netu:") and named & set(u["cover"]))]


def analyze_window(rec, cal, vocab_p, vocab_np, blame):
    w = Window(rec)
    out = {}

    def put(name, level, res):
        kind, val = res
        if kind == "fixed":
            val = sorted(val)
        elif kind == "grid":
            val = [(kn, sorted(v)) for kn, v in val]
        out[name] = dict(kind=kind, level=level, value=val)

    r = dict(id=rec["id"], family=rec["family"], split=rec["split"], truth=rec["truth"], faults=rec["faults"],
             outputs=out, timing={}, user=user_impact(w), window_error=rec.get("error"))
    r["truth_instances"] = sorted({x for l in rec["truth"] for x in blame.get(l, [l.split(".")[0]])})
    t = time.time()
    dp = build_design(w, cal, vocab_p, pairs=True)
    dn = build_design(w, cal, vocab_np, pairs=False)
    r["timing"]["build"] = time.time() - t
    cm = class_of(dp)
    r["classes"] = {l: "|".join(sorted(c)) for l, c in cm.items()}
    cmn = class_of(dn)
    r["variant_classes"] = {}
    r["blame"] = blame
    t = time.time()
    dg = Rashomon(alpha=0.01).diagnose(dp)
    r["timing"]["rashomon"] = time.time() - t
    put("rashomon", "locus", ("fixed", dg.flagged()))
    r["rashomon_unexplained"] = len(unexplained_calls(dg))
    r["rashomon_findings"] = [dict(primary=f.primary, q=round(float(f.intensity), 4), lr=round(float(f.deviance), 1),
                                   phi=round(float(f.dispersion), 2), alts=[a[0][0] for a in f.alternatives[:3]])
                              for f in dg.findings]
    # did the injected fault do anything?  Plain excess of bad outcomes at the true locus, in standard errors of
    # independent trials.  Deliberately *without* the burst correction, so a short outage counts as an effect even
    # where Rashomon's burst-robust test cannot certify it; the label must not favour one detector.
    ci = {l: i for i, l in enumerate(dp.loci)}
    csc = dp.csc
    r["truth_z"] = {}
    for l in rec["truth"]:
        z = 0.0
        if l in ci:
            lo, hi = csc.indptr[ci[l]], csc.indptr[ci[l] + 1]
            _, U, info, _ = remainder_score(dp, csc.indices[lo:hi], csc.data[lo:hi])
            z = U / np.sqrt(info) if info > 0 else 0.0
        r["truth_z"][l] = round(float(z), 2)
    dsh, sh_tests = diagnose(dp, w)
    put("rashomon_shared", "locus", ("fixed", dsh.flagged()))
    r["shared_merges"] = [dict(locus=f.primary, members=[c[0] for c in f.components], split=f.split)
                          for f in dsh.findings
                          if f.components]
    r["shared_tests"] = sorted(sh_tests, key=lambda t: -t["z"])[:3]
    grid = []
    for a in ALPHA_GRID:
        da = Rashomon(alpha=a, residual_alpha=a).diagnose(dp)
        grid.append((a, set(da.flagged()) | ({UNEXPLAINED} if unexplained_calls(da) else set())))
    put("rashomon_cal", "locus", ("grid", grid))
    r["variant_unexplained"] = {"rashomon_shared": len(dsh.unexplained)}
    for name, dsg, kw, classes in (("rashomon_nopairs", dn, {}, cmn), ("rashomon_binomial", dp, dict(temporal=False), None),
                                   ("rashomon_hac", dp, dict(hac_lag=1), None)):
        d2 = Rashomon(alpha=0.01, **kw).diagnose(dsg)
        put(name, "locus", ("fixed", d2.flagged()))
        r["variant_unexplained"][name] = len(unexplained_calls(d2))
        if classes is not None:
            r["variant_classes"][name] = {l: "|".join(sorted(classes.get(l, {l}))) for l in
                                          set(d2.flagged()) | set(rec["truth"])}
    put("k8s_probe", "instance", k8s_probe(w))
    put("envoy_outlier", "instance", envoy_outlier(w))
    put("server_metrics", "instance", server_metrics(w, cal))
    put("peer_outlier", "instance", peer_outlier(w, cal))
    put("panorama", "instance", panorama(w, cal))
    put("vote007", "locus", B.vote007(None, dp))
    put("deepview", "locus", B.deepview(None, dp))
    for pb in (0.03, 0.1, 0.3):
        put(f"flock_pb{pb}", "locus", B.flock(None, dp, p_bad=pb))
    r["n_groups"], r["n_tests"] = int(len(dp.n)), float(dp.n.sum())
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/data/real")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "real"))
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    paths = sorted(glob.glob(os.path.join(a.data, "windows", "w*.json.gz")))
    calib = []
    others = []
    for p in paths:
        rec = load(p)
        if rec["family"] == "calib":
            calib.append(Window(rec))
        elif rec.get("error") and rec["t1"] - rec["t0"] < 1.0:
            print("skipping failed window", p, rec["error"][:200])
        else:
            others.append(p)
    cal = Cal(calib)
    add_total_thresholds(cal, calib)
    with open(os.path.join(a.out, "calibration.json"), "w") as fh:
        json.dump(cal.summary(), fh, indent=1, default=float)
    ref = calib[0].rec
    vocab_p, app_of, node_of = vocabulary(cal, ref["short"], ref["pods"], pairs=True)
    vocab_np, _, _ = vocabulary(cal, ref["short"], ref["pods"], pairs=False)
    blame = blame_map(vocab_p, app_of, node_of)
    print(f"calibration: {len(calib)} windows; vocabulary {len(vocab_p)} loci ({len(vocab_np)} without pairs)",
          flush=True)
    from multiprocessing import Pool
    global _CTX
    _CTX = (cal, vocab_p, vocab_np, blame)
    with Pool(a.workers) as pool, open(os.path.join(a.out, "eval_records.jsonl"), "w") as fh:
        for i, r in enumerate(pool.imap_unordered(_work, others, chunksize=1), 1):
            fh.write(json.dumps(r, default=float) + "\n")
            if i % 20 == 0:
                print(f"{i}/{len(others)}", flush=True)
    print("wrote", os.path.join(a.out, "eval_records.jsonl"))


_CTX = None


def _work(path):
    cal, vp, vn, blame = _CTX
    rec = load(path)
    try:
        return analyze_window(rec, cal, vp, vn, blame)
    except Exception as e:
        import traceback
        return dict(id=rec["id"], family=rec["family"], split=rec["split"], error=repr(e), tb=traceback.format_exc())


if __name__ == "__main__":
    main()
