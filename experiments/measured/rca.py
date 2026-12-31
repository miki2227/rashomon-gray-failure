"""Two applications measured by others: evidence graphs from the RCAEval trials (see rca_extract.py)."""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/measured")]
from clustered import View, answers, attribute  # noqa: E402
from rashomon import Evidence  # noqa: E402

FLOOR = 1e-3


def case(path, which):
    """(design, views by name) of one window."""
    z = np.load(path)
    names, m = list(z[f"{which}_names"]), z[f"{which}_m"]
    cn, ck, nb, kb = (z[f"{which}_{x}"].astype(float) for x in ("cal_n", "cal_k", "win_n", "win_k"))
    ok = np.flatnonzero((m >= 20) & (nb.sum(1) > 0))
    loci, covers = {}, []
    for g in ok:
        kind, a, b, op = names[g].split("|", 3)
        cov = {"work": [a, f"{a}/{op}"], "call": [a, b, f"{a}->{b}"], "wait": [b, f"{a}->{b}"], "path": [a]}[kind]
        covers.append(cov)
        loci.update(dict.fromkeys(cov))
    ev = Evidence(list(loci), n_bins=nb.shape[1])
    for g, cov in zip(ok, covers):
        p0 = max((ck[g].sum() + 0.5) / (cn[g].sum() + 1), FLOOR)
        ev.add(cov, nb[g].sum(), kb[g].sum(), -np.log1p(-p0), label=names[g], nb=nb[g], kb=kb[g])
    d = ev.build()
    base = np.array([m[names.index(l)] for l in d.labels], float)
    views = {
        "5 s": View.time(d.nb, d.kb, 1, min_clusters=8, m=base),
        "30 s": View.time(d.nb, d.kb, 6, min_clusters=8, m=base),
        "60 s": View.time(d.nb, d.kb, 12, min_clusters=6, m=base),
    }
    return d, views


def service(x):
    return x.split("/")[0]


def files(split, data=ROOT / "data/revision/rca_trials"):
    """The first repetition of every fault is for development, the others are for the test."""
    return [f for f in sorted(data.glob("*.npz")) if (f.stem.rsplit("_", 1)[1] == "1") == (split == "dev")]


def touches(x):
    return x.split("->") if "->" in x else [x.split("/")[0]]


def one(path):
    """Rows of the study: one healthy and one fault window of a case."""
    truth, out = path.stem.split("_")[1], []
    for w in ("healthy", "fault"):
        d, v = case(path, w)
        sets = {"time": [v["5 s"]], "corrected": [v["5 s"], v["30 s"], v["60 s"]]}
        res = {m: attribute(r, touches, d.loci) for m, r in answers(d, sets).items()}
        out.append(dict(id=f"{path.stem}/{w}", part=path.stem.split("_")[0], fault=w == "fault", counts=True,
                        res={m: (r == [truth], truth in r, len(r), r.index(truth) + 1 if truth in r else 0) for m, r in res.items()}))
    return out


def jobs(split):
    return files(split)
