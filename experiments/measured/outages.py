"""Real outages, one observation per probe and *round*: does the correction do its job on real data?

`experiments/incidents.py` turned each probe into one outcome per hour by hand.  Here every four-minute round counts, so
the dependence between rounds is left to the method."""

import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments"), str(ROOT / "experiments/measured")]
import incidents as I  # noqa: E402
from clustered import View, answers  # noqa: E402
from rashomon import Evidence  # noqa: E402

DATA = {"dev": "data/incidents", "test": "data/incidents_test/data"}
TARGETS = list(I.TARGETS.values())


def bits(x, n):
    return np.array([x >> t & 1 for t in range(n)], bool)


def rounds(rec, d):
    """Per probe: rounds without any answer, and per target the rounds it missed although another one answered."""
    n, out = rec["rounds"], {}
    for p in rec["panel"]:
        ok = [bits(o, n) for _, o in rec["windows"][str(d)].get(p, [(0, 0)] * 3)]
        alive = ok[0] | ok[1] | ok[2]
        out[p] = (~alive, alive, [alive & ~o for o in ok])
    return out


def baselines(rec, leave=None):
    """As in incidents.py, with each quiet day contributing its share of lost rounds instead of a yes or no."""
    cal = [rounds(rec, d) for d in rec["calibration"] if d != leave]
    keep = [p for p in rec["panel"] if np.mean([c[p][0].mean() for c in cal]) < 0.5]
    cut = {p: ([c[p][0].mean() for c in cal], len(cal)) for p in keep}
    miss = {(p, i): ([c[p][2][i].sum() / c[p][1].sum() for c in cal if c[p][1].any()],) for p in keep for i in range(3)}
    miss = {x: (k, len(k)) for x, (k,) in miss.items() if not k or np.mean(k) < 0.5}  # a path that never works tells nothing

    def shrink(t):
        m = max(sum(sum(k) for k, _ in t.values()) / max(sum(n for _, n in t.values()), 1), 1e-3)
        return {x: max(I.FLOOR, (sum(k) + I.STRENGTH * m) / (n + I.STRENGTH)) for x, (k, n) in t.items()}

    return keep, shrink(cut), shrink(miss)


def design(rec, d, base):
    keep, p_cut, p_miss = base
    size = Counter(rec["panel"][p][1] for p in keep)
    loci = ["atlas"] + [f"CC{c}" for c in sorted({rec["panel"][p][0] for p in keep})] + [f"AS{a}" for a in sorted(a for a, n in size.items() if n >= 3)]
    loci += [f"root{t}" for t in TARGETS] + [f"{x}->root{t}" for x in loci[1:] for t in TARGETS]
    ev, now, one = Evidence(loci, n_bins=rec["rounds"]), rounds(rec, d), np.ones(rec["rounds"])
    for p in keep:
        cc, a = rec["panel"][p]
        net = [f"AS{a}"] if size[a] >= 3 else []
        cut, alive, miss = now[p]
        ev.add(["atlas", f"CC{cc}", *net], len(cut), cut.sum(), -math.log1p(-p_cut[p]), label=(p, "-"), nb=one, kb=cut)
        for i, t in enumerate(TARGETS):
            if alive.any() and (p, i) in p_miss:
                ev.add([f"root{t}", *(f"{x}->root{t}" for x in [f"CC{cc}", *net])], alive.sum(), miss[i].sum(),
                       -math.log1p(-p_miss[p, i]), label=(p, t), nb=alive, kb=miss[i])
    des = ev.build()
    views = {f"{w} round{'s' * (w > 1)}": View.time(des.nb, des.kb, w, min_clusters=4) for w in (1, 3)}
    views["observer 3"] = View.groups(des, [l[0] for l in des.labels], min_clusters=3)
    return des, views


def one(job):
    """Rows of the study: the outage hour, the control hours, and each calibration day against the other ones."""
    path, r = job
    rec = I.load(Path(path), r)
    base, out = baselines(rec), []
    home = {f"AS{a}": f"CC{c}" for c, a in rec["panel"].values()}
    seen = I.visibility(rec, r, I.baselines(rec)[0])["visible"]
    for d in [0, *rec["control"], *rec["calibration"]]:
        t, o = design(rec, d, baselines(rec, d) if d in rec["calibration"] else base)
        sets = {"time": [o["1 round"]], "corrected": [o["1 round"], o["3 rounds"], o["observer 3"]]}
        res = {m: I.verdict([set(f) for f in x], home) for m, x in answers(t, sets).items()}
        judged = {m: (*reversed(I.judge(x, r["truth"])), len(x)) for m, x in res.items()}
        # an outage that few probes could see is not a miss, and hours before the 2022 war outages are not quiet
        out.append(dict(id=f"{r['id']}/{d}", part=r["kind"], fault=d == 0, counts=seen if d == 0 else not r["id"].startswith("ua-"), res=judged))
    return out


def jobs(split):
    return [(p, r) for r in I.incidents(split)[0] for p in [ROOT / DATA[split]] if (p / f"{r['id']}.json.gz").exists()]
