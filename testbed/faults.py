"""Real fault injection on the kind + Istio + Online Boutique testbed.

Every fault is injected with a real mechanism and maps to one ground-truth locus:

  family          mechanism                                                    locus
  ep_5xx          Envoy fault filter, callee inbound, one gRPC method, one pod X.ep:<method>
  srv_5xx         Envoy fault filter, callee inbound, all methods, one pod     X.srv
  srv_slow        Envoy fault filter delay (200-800 ms), inbound, one pod      X.srv
  cpu_throttle    in-place pod resize to a 25-80 mCPU limit (CFS throttling)    X.srv
  crash           container runtime kills the app container repeatedly         X.proc
  client_fault    Envoy fault filter on a caller pod's *outbound* traffic      A.cli
  observer_fault  same, on a load-generator pod (an external observer)         lg-i.cli
  edge_fault      Istio VirtualService fault, sourceLabels app=S, host T       edge:S->T
  pair_fault      iptables random drop in A's network namespace towards B      pair:A->B
  nic_loss        tc netem packet loss on a node's interface                   nic:N
  host_cpu        CPU-hog pod pinned to a node                                 host:N.cpu
  bad_deploy      Envoy fault filter on every pod of a service, one method     svc:S.ep:<method>

All functions shell out to kubectl / docker on the host that runs the kind cluster.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time

NS = "ob"
NODES = ["gray-worker", "gray-worker2", "gray-worker3"]
NODE_ALIAS = {"gray-worker": "node-a", "gray-worker2": "node-b", "gray-worker3": "node-c"}
GRPC_PKG = {
    "cartservice": "hipstershop.CartService", "productcatalogservice": "hipstershop.ProductCatalogService",
    "currencyservice": "hipstershop.CurrencyService", "recommendationservice": "hipstershop.RecommendationService",
    "shippingservice": "hipstershop.ShippingService", "checkoutservice": "hipstershop.CheckoutService",
    "paymentservice": "hipstershop.PaymentService", "emailservice": "hipstershop.EmailService",
    "adservice": "hipstershop.AdService",
}
# methods that carry traffic under the load generator's mix
METHODS = {
    "cartservice": ["GetCart", "AddItem", "EmptyCart"],
    "productcatalogservice": ["GetProduct", "ListProducts"],
    "currencyservice": ["Convert", "GetSupportedCurrencies"],
    "recommendationservice": ["ListRecommendations"],
    "shippingservice": ["GetQuote", "ShipOrder"],
    "checkoutservice": ["PlaceOrder"],
    "paymentservice": ["Charge"],
    "emailservice": ["SendOrderConfirmation"],
    "adservice": ["GetAds"],
}
CALLERS = ["frontend", "checkoutservice", "recommendationservice"]  # services with HTTP/gRPC children
EDGES = [("frontend", s) for s in ("cartservice", "productcatalogservice", "currencyservice", "recommendationservice",
                                    "shippingservice", "checkoutservice", "adservice")] + \
        [("checkoutservice", s) for s in ("cartservice", "productcatalogservice", "currencyservice", "shippingservice",
                                          "paymentservice", "emailservice")] + \
        [("recommendationservice", "productcatalogservice")]


def sh(cmd, check=True, input=None, timeout=60):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, input=input, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd}\n{r.stderr.strip()}")
    return r.stdout


def kubectl_apply(obj: dict):
    sh(f"kubectl -n {NS} apply -f -", input=json.dumps(obj))


def kubectl_delete(kind: str, name: str):
    sh(f"kubectl -n {NS} delete {kind} {name} --ignore-not-found --wait=false", check=False)


def pods():
    """Current pod metadata: name -> dict(ip, node, app, ready, restarts, uid)."""
    js = json.loads(sh(f"kubectl -n {NS} get pods -o json"))
    out = {}
    for p in js["items"]:
        md, st = p["metadata"], p.get("status", {})
        if md.get("deletionTimestamp"):
            continue
        app = md.get("labels", {}).get("app")
        cs = {c["name"]: c for c in st.get("containerStatuses", [])}
        out[md["name"]] = dict(ip=st.get("podIP"), node=p["spec"].get("nodeName"), app=app, uid=md["uid"],
                               ready=all(c.get("ready") for c in cs.values()) if cs else False,
                               restarts=sum(c.get("restartCount", 0) for c in cs.values()),
                               probes={c["name"]: {k: c[k].get("periodSeconds", 10) for k in
                                                   ("readinessProbe", "livenessProbe") if k in c}
                                       for c in p["spec"]["containers"]})
    return out


# ----------------------------------------------------------------- Envoy fault filter
def _fault_filter(name, selector, context, abort_pct=None, delay_pct=None, delay_s=0.5, path=None, http=False):
    fault = {}
    if abort_pct:
        ab = {"percentage": {"numerator": int(abort_pct * 1_000_000), "denominator": "MILLION"}}
        ab.update({"http_status": 503} if http else {"grpc_status": 14})
        fault["abort"] = ab
    if delay_pct:
        fault["delay"] = {"fixed_delay": f"{delay_s:.3f}s",
                          "percentage": {"numerator": int(delay_pct * 1_000_000), "denominator": "MILLION"}}
    if path:
        fault["headers"] = [{"name": ":path", "string_match": {"exact": path}}]
    return {
        "apiVersion": "networking.istio.io/v1alpha3", "kind": "EnvoyFilter",
        "metadata": {"name": name, "namespace": NS},
        "spec": {"workloadSelector": {"labels": selector}, "configPatches": [{
            "applyTo": "HTTP_FILTER",
            "match": {"context": context, "listener": {"filterChain": {"filter": {
                "name": "envoy.filters.network.http_connection_manager",
                "subFilter": {"name": "envoy.filters.http.router"}}}}},
            "patch": {"operation": "INSERT_BEFORE", "value": {
                "name": "gf.fault",
                "typed_config": {"@type": "type.googleapis.com/envoy.extensions.filters.http.fault.v3.HTTPFault",
                                 **fault}}}}]},
    }


def _label_pod(pod, key, val):
    sh(f"kubectl -n {NS} label pod {pod} {key}={val} --overwrite")


def _unlabel_pod(pod, key):
    sh(f"kubectl -n {NS} label pod {pod} {key}- ", check=False)


# ----------------------------------------------------------------- container helpers
def _container_id(node, pod_uid, name="server"):
    out = sh(f"docker exec {node} crictl ps -q --name '^{name}$' --label io.kubernetes.pod.uid={pod_uid}").split()
    return out[0] if out else None


def _container_pid(node, cid):
    return int(sh(f"docker exec {node} crictl inspect --output go-template --template '{{{{.info.pid}}}}' {cid}").strip())


# ----------------------------------------------------------------- the faults
class Fault:
    """inject() starts the fault, stop() removes it; .locus is the ground truth; .meta is recorded."""

    family = ""

    def __init__(self, **kw):
        self.kw = kw
        self.locus = ""
        self.meta = {}
        self._threads = []

    def inject(self):
        raise NotImplementedError

    def stop(self):
        pass

    def tick(self, t_rel):
        """Called about once a second during the window (for faults that act repeatedly)."""


class EnvoyInbound(Fault):
    def __init__(self, fid, pod=None, service=None, method=None, abort=None, delay=None, delay_s=0.5, family=""):
        super().__init__()
        self.family = family
        self.fid, self.pod, self.service, self.method = fid, pod, service, method
        self.abort, self.delay, self.delay_s = abort, delay, delay_s
        self.name = f"gf-{fid}"

    def inject(self):
        http = (self.service or "").startswith("frontend")
        path = f"/{GRPC_PKG[self.service]}/{self.method}" if self.method else None
        if self.pod:
            _label_pod(self.pod, "gf-target", self.fid)
            sel = {"gf-target": self.fid}
        else:
            sel = {"app": self.service}
        kubectl_apply(_fault_filter(self.name, sel, "SIDECAR_INBOUND", self.abort, self.delay, self.delay_s, path,
                                    http=http))

    def stop(self):
        kubectl_delete("envoyfilter", self.name)
        if self.pod:
            _unlabel_pod(self.pod, "gf-target")


class EnvoyOutbound(Fault):
    def __init__(self, fid, pod, abort, http=False, family=""):
        super().__init__()
        self.family = family
        self.fid, self.pod, self.abort, self.http = fid, pod, abort, http
        self.name = f"gf-{fid}"

    def inject(self):
        _label_pod(self.pod, "gf-src", self.fid)
        kubectl_apply(_fault_filter(self.name, {"gf-src": self.fid}, "SIDECAR_OUTBOUND", self.abort, http=self.http))

    def stop(self):
        kubectl_delete("envoyfilter", self.name)
        _unlabel_pod(self.pod, "gf-src")


class EdgeFault(Fault):
    family = "edge_fault"

    def __init__(self, fid, src, dst, abort):
        super().__init__()
        self.fid, self.src, self.dst, self.abort = fid, src, dst, abort
        self.name = f"gf-{fid}"

    def inject(self):
        host = f"{self.dst}.{NS}.svc.cluster.local"
        kubectl_apply({"apiVersion": "networking.istio.io/v1", "kind": "VirtualService",
                       "metadata": {"name": self.name, "namespace": NS},
                       "spec": {"hosts": [host], "http": [
                           {"match": [{"sourceLabels": {"app": self.src}}],
                            "fault": {"abort": {"grpcStatus": "UNAVAILABLE", "percentage": {"value": 100 * self.abort}}},
                            "route": [{"destination": {"host": host}}]},
                           {"route": [{"destination": {"host": host}}]}]}})

    def stop(self):
        kubectl_delete("virtualservice", self.name)


class PairDrop(Fault):
    family = "pair_fault"

    def __init__(self, fid, src_pod, src_node, src_uid, dst_ip, prob):
        super().__init__()
        self.fid, self.src_pod, self.node, self.uid, self.dst_ip, self.prob = fid, src_pod, src_node, src_uid, dst_ip, prob
        self.pid = None

    def _rule(self, op):
        return (f"docker exec {self.node} nsenter -t {self.pid} -n iptables {op} OUTPUT -d {self.dst_ip} -p tcp "
                f"-m statistic --mode random --probability {self.prob:.4f} -j DROP")

    def inject(self):
        cid = _container_id(self.node, self.uid, "istio-proxy")
        self.pid = _container_pid(self.node, cid)
        sh(self._rule("-I"))

    def stop(self):
        if self.pid:
            sh(self._rule("-D"), check=False)


class NicLoss(Fault):
    family = "nic_loss"

    def __init__(self, fid, node, loss):
        super().__init__()
        self.fid, self.node, self.loss = fid, node, loss

    def inject(self):
        sh(f"docker exec {self.node} tc qdisc add dev eth0 root netem loss {100 * self.loss:.2f}%")

    def stop(self):
        sh(f"docker exec {self.node} tc qdisc del dev eth0 root", check=False)


class HostCpu(Fault):
    family = "host_cpu"

    def __init__(self, fid, node, spinners, cpu_request="2"):
        super().__init__()
        self.fid, self.node, self.spinners, self.req = fid, node, spinners, cpu_request
        self.name = f"gf-hog-{fid}"

    def inject(self):
        loop = f"for i in $(seq {self.spinners}); do (while :; do :; done) & done; wait"
        kubectl_apply({"apiVersion": "v1", "kind": "Pod",
                       "metadata": {"name": self.name, "namespace": NS,
                                    "annotations": {"sidecar.istio.io/inject": "false"}, "labels": {"gf": "hog"}},
                       "spec": {"nodeName": self.node, "terminationGracePeriodSeconds": 0,
                                "containers": [{"name": "hog", "image": "busybox:1.36", "command": ["sh", "-c", loop],
                                                "resources": {"requests": {"cpu": self.req}}}]}})
        for _ in range(60):  # wait until it runs
            st = sh(f"kubectl -n {NS} get pod {self.name} -o jsonpath='{{.status.phase}}'", check=False)
            if st.strip() == "Running":
                return
            time.sleep(1)

    def stop(self):
        sh(f"kubectl -n {NS} delete pod {self.name} --grace-period=0 --force --ignore-not-found", check=False)


def cpu_usage_m(node, pod_uid, seconds=3.0):
    """CPU use of a pod's `server` container in millicores, from two crictl samples."""
    cid = _container_id(node, pod_uid, "server")
    if not cid:
        return 0.0

    def sample():
        c = json.loads(sh(f"docker exec {node} crictl stats -o json {cid}"))["stats"][0]["cpu"]
        return int(c["timestamp"]), int(c["usageCoreNanoSeconds"]["value"])

    t0, u0 = sample()
    time.sleep(seconds)
    t1, u1 = sample()
    return 1000.0 * (u1 - u0) / max(t1 - t0, 1)


class CpuThrottle(Fault):
    family = "cpu_throttle"

    def __init__(self, fid, pod, limit_m):
        super().__init__()
        self.fid, self.pod, self.limit = fid, pod, limit_m

    def _resize(self, req, lim):
        patch = {"spec": {"containers": [{"name": "server", "resources": {"requests": {"cpu": req},
                                                                           "limits": {"cpu": lim}}}]}}
        sh(f"kubectl -n {NS} patch pod {self.pod} --subresource resize -p '{json.dumps(patch)}'")

    def inject(self):
        self._resize(f"{max(5, self.limit // 2)}m", f"{self.limit}m")

    def stop(self):
        self._resize("100m", "1")


class Crash(Fault):
    family = "crash"

    def __init__(self, fid, pod, node, uid, every_s=10.0):
        super().__init__()
        self.fid, self.pod, self.node, self.uid, self.every = fid, pod, node, uid, every_s
        self._next = 0.0
        self.kills = []

    def inject(self):
        self._next = 0.0

    def tick(self, t_rel):
        if t_rel >= self._next:
            cid = _container_id(self.node, self.uid, "server")
            if cid:
                sh(f"docker exec {self.node} crictl stop -t 0 {cid}", check=False)
                self.kills.append(round(t_rel, 2))
            self._next = t_rel + self.every
        self.meta["kills"] = self.kills


def node_alias(n):
    return NODE_ALIAS.get(n, n)
