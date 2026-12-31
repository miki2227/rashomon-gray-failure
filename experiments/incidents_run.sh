#!/bin/bash
# The real-outage test from download to report, with nobody connected (docs/RUNNING_ON_EC2.md).
#   bash experiments/incidents_run.sh <directory> [split]
# Started by systemd, so it does not depend on an SSH session. Progress and the report go to the serial console:
#   aws ec2 get-console-output --latest --output text --instance-id <id>
# The machine powers itself off at the end; launch it so that power off means *stop*, not terminate.
set -uo pipefail
D=$1; SPLIT=${2:-test}; PY=${PY:-$HOME/venv/bin/python}; mkdir -p "$D/data" "$D/results"
cd "$(dirname "$0")/.." || exit 1
export OMP_NUM_THREADS=1
say() { echo "[incidents] $(date -u +%H:%M) $*" | tee -a "$D/progress.log" | sudo tee /dev/console > /dev/null; }
count() { ls "$D/data" | grep -c 'json.gz$'; }

{ git log -1 --format='%H %D'; "$PY" -m pip freeze; } > "$D/versions.txt" 2>&1
say "start: $(git log -1 --format='%h %D')"
"$PY" -m pytest -q tests/test_incidents.py tests/test_core.py > "$D/tests.log" 2>&1 || say "FAILED tests: $(tail -1 "$D/tests.log")"
say "tests: $(tail -1 "$D/tests.log")"
(while sleep 600; do say "$(count) outages downloaded"; done) & reporter=$!
for try in 1 2 3 4 5 6; do  # finished outages are kept, so each attempt only fills the gaps
  "$PY" experiments/incidents.py fetch --split "$SPLIT" --data "$D/data" >> "$D/fetch.log" 2>&1 && break
  say "attempt $try: $(grep -c FAILED "$D/fetch.log") failures so far, $(count) outages complete"; sleep 60
done
kill $reporter
(cd "$D/data" && sha256sum *.json.gz > ../SHA256SUMS)
say "downloaded $(count) outages; analyzing once"
"$PY" experiments/incidents.py analyse --split "$SPLIT" --data "$D/data" --out "$D/results" > "$D/analysis.log" 2>&1 ||
  say "ANALYSIS FAILED: $(tail -2 "$D/analysis.log")"
head -30 "$D/results/$SPLIT.md" 2> /dev/null | while read -r line; do say "$line"; done
say "FINISHED"; sync; sleep 30; sudo shutdown -h now
