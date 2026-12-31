#!/bin/bash
# One real-cluster run from an empty machine to the final report, with nobody connected.
#
#   bash testbed/unattended.sh <name> <older-tag> <run.py arguments...>
#
# Started by systemd at boot (docs/RUNNING_ON_EC2.md), so it does not depend on any SSH session. Steps: tests,
# cluster setup, a short rehearsal of the whole pipeline, collection, the planned analysis (once), checksums, power
# off. Progress and the final report go to the serial console, which can be read without logging in:
#   aws ec2 get-console-output --latest --output text --instance-id <id>
# Everything stays in /data/<name>. The machine must be launched so that power off means *stop*, not terminate.
set -uo pipefail
NAME=$1; OLD=$2; shift 2
REPO=$(cd "$(dirname "$0")/.." && pwd); PY=${PY:-$HOME/venv/bin/python}; ROOT=${ROOT:-/data}
D=$ROOT/$NAME; mkdir -p "$D/results"; cd "$REPO" || exit 1
export OMP_NUM_THREADS=1

say() { echo "[$NAME] $(date -u +%H:%M) $*" | tee -a "$D/progress.log" | sudo tee /dev/console > /dev/null; }
power_off() { say "$1"; sync; sleep 20; sudo shutdown -h now; exit; }
windows() { ls "$1/windows" 2> /dev/null | grep -c 'json.gz$'; }

# Collect windows; run.py skips finished ones, so a crash of the driver costs one window, not the run.
collect() {  # <directory> <arguments...>
  local out=$1 try; shift
  mkdir -p "$out"
  for try in 1 2 3 4 5 6; do
    timeout 6h "$PY" testbed/run.py --out "$out" "$@" >> "$out/run.log" 2>&1 && return 0
    say "collection stopped (attempt $try) after $(windows "$out") windows: $(tail -1 "$out/run.log" | cut -c1-200)"
    kubectl -n ob get envoyfilter,virtualservice,pod -o name 2> /dev/null | grep '/gf-' |
      xargs -r kubectl -n ob delete --ignore-not-found > /dev/null 2>&1
    sleep 30
  done
  return 1
}
analyze() {  # <code> <data> <results>
  mkdir -p "$3"
  (cd "$1" && "$PY" testbed/analyze.py --data "$2" --out "$3" --workers 16) >> "$D/analysis.log" 2>&1
}

{ git log -1 --format='%H %D'; uname -a; "$PY" -m pip freeze; } > "$D/versions.txt" 2>&1
say "start: $(git log -1 --format='%h %D')"
"$PY" -m pytest -q tests > "$D/tests.log" 2>&1 || power_off "FAILED: tests: $(tail -1 "$D/tests.log")"
say "tests: $(tail -1 "$D/tests.log")"

for try in 1 2; do
  bash testbed/setup.sh > "$D/setup$try.log" 2>&1 && ok=1 && break
  ok=0; say "setup attempt $try failed: $(tail -1 "$D/setup$try.log" | cut -c1-200)"
  kind delete cluster --name gray > /dev/null 2>&1
done
[ "$ok" = 1 ] || power_off "FAILED: cluster setup"
kubectl -n ob rollout status deployment --timeout=600s > /dev/null 2>&1 || power_off "FAILED: pods not ready"
kubectl version > "$D/cluster.txt" 2>&1; kubectl -n ob get pods -o wide >> "$D/cluster.txt" 2>&1
sleep 120  # let caches and connection pools warm up
say "cluster ready"

# Rehearsal on throw-away windows: a broken pipeline should show up now and not after five hours.
R=$ROOT/rehearsal
collect "$R" --calib 3 --healthy 1 --per-family 1 --families srv_5xx,pair_fault,cpu_throttle --seed 99
bad=$(grep -c 'err=[^N]' "$R/run.log"); n=$(windows "$R")
[ "$n" -ge 11 ] && [ "$bad" -le 2 ] || power_off "FAILED: rehearsal collected $n of 11 windows, $bad with errors"
if analyze "$REPO" "$R" "$R/results" && "$PY" testbed/report.py --records "$R/results/eval_records.jsonl" \
    >> "$D/analysis.log" 2>&1; then say "rehearsal passed"
else say "rehearsal: collection works, ANALYSIS FAILED; collecting anyway, analysis can be repeated"; fi

(while sleep 600; do say "$(windows "$D") windows; $(tail -1 "$D/run.log" | cut -c1-24), errors: $(grep -c 'err=[^N]' "$D/run.log")"; done) &
reporter=$!
collect "$D" "$@"; status=$?
kill $reporter
say "collection finished (status $status): $(windows "$D") windows, $(grep -c 'err=[^N]' "$D/run.log") with errors"
(cd "$D" && sha256sum windows/*.json.gz > SHA256SUMS)

# The analysis in the plan, once: this version, the older tagged version, then the report comparing them.
analyze "$REPO" "$D" "$D/results" || say "ANALYSIS FAILED: $(tail -1 "$D/analysis.log" | cut -c1-200)"
git worktree add -f "$ROOT/older" "$OLD" >> "$D/analysis.log" 2>&1
analyze "$ROOT/older" "$D" "$D/older" || say "analysis with $OLD failed: $(tail -1 "$D/analysis.log" | cut -c1-200)"
"$PY" testbed/report.py --records "$D/results/eval_records.jsonl" --older "$D/older/eval_records.jsonl" \
  > "$D/report.out" 2>> "$D/analysis.log" && say "REPORT" && sudo tee /dev/console < "$D/report.out" > /dev/null
power_off "DONE"
