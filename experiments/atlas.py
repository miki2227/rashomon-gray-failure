"""Replay the paired DNS observations in results/atlas/PLAN.md.

    python experiments/atlas.py --prepare data/atlas > results/atlas/panel.json
    python experiments/atlas.py > results/atlas/rounds.csv
"""

import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

START = 1752271200  # 2025-07-11 22:00 UTC
HISTORY = 48
ROUNDS = 49
RESOLVERS = ("Cloudflare", "Quad9")


def measurements(path, mid):
    trials = defaultdict(list)
    for r in json.loads((path / f"{mid}.json").read_bytes()):
        hour = (r["timestamp"] - START) // 3600
        if r["msm_id"] != mid or not 0 <= hour < HISTORY + ROUNDS:
            raise ValueError("unexpected measurement or time range")
        if "result" in r:
            trials[hour, r["prb_id"]].append(0)
        elif "timeout" in r.get("error", {}):
            trials[hour, r["prb_id"]].append(1)
    return {key: v[0] for key, v in trials.items() if len(set(v)) == 1}


def prepare(path):
    a, b = (measurements(path, mid) for mid in (117030232, 117031380))
    pairs = [{} for _ in range(HISTORY + ROUNDS)]
    for h, p in a.keys() & b.keys():
        pairs[h][p] = (a[h, p], b[h, p])
    counts = defaultdict(list)
    for row in pairs[:HISTORY]:
        for p, outcomes in row.items():
            counts[p].append(outcomes)
    history = {p: (len(v), *map(sum, zip(*v))) for p, v in counts.items() if len(v) >= 36}
    rates = []
    rounds = []
    for hour, row in enumerate(pairs):
        panel = row.keys() & history.keys()
        if not panel:
            raise ValueError(f"no paired observations in hour {hour}")
        if hour < HISTORY:
            rates.append([sum(row[p][i] for p in panel) / len(panel) for i in range(2)])
        else:
            # No probe IDs, addresses, answers or cross-round identifiers leave the raw archive.
            groups = Counter(history[p] + row[p] for p in panel)
            rounds.append([(*g, n) for g, n in sorted(groups.items())])
    return dict(panel_size=len(history), calibration_max=list(map(max, zip(*rates))), rounds=rounds)


def replay(panel):
    from rashomon import Evidence, Rashomon

    for offset, groups in enumerate(panel["rounds"]):
        n = sum(g[-1] for g in groups)
        probes = [f"probe-{i}" for i in range(n)]
        ev = Evidence([*RESOLVERS, *probes])
        names = iter(probes)
        bad = [0, 0]
        for total, k_a, k_b, a, b, count in groups:
            for _ in range(count):
                probe = next(names)
                for i, (k, fail) in enumerate(((k_a, a), (k_b, b))):
                    ev.add([probe, RESOLVERS[i]], 1, fail, -math.log1p(-(k + 0.5) / (total + 1)))
                    bad[i] += fail
        diag = Rashomon().diagnose(ev.build())
        flagged = diag.flagged()
        hour = datetime.fromtimestamp(START + (HISTORY + offset) * 3600, timezone.utc)
        above = [k / n > limit for k, limit in zip(bad, panel["calibration_max"])]
        yield (hour.strftime("%Y-%m-%dT%HZ"), n, *bad, *(int(k * 2 > n) for k in bad),
               *map(int, above), *(int(r in flagged) for r in RESOLVERS),
               len(flagged.intersection(probes)), len(diag.unexplained))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare", type=Path, help="directory with the two RIPE Atlas result files")
    args = ap.parse_args()
    if args.prepare:
        print(json.dumps(prepare(args.prepare), separators=(",", ":")).replace("]],[[", "]],\n[["))
    else:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["utc", "pairs", "timeouts_cf", "timeouts_q9", "majority_cf", "majority_q9",
                         "above_max_cf", "above_max_q9", "rashomon_cf", "rashomon_q9", "probes", "unexplained"])
        writer.writerows(replay(json.loads((ROOT / "results/atlas/panel.json").read_bytes())))
