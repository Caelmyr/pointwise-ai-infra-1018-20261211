#!/usr/bin/env bash
# Re-runnable evidence-aware training handoff.
#
# Spool A: complete collection prefix, normal scan -> stage -> approve -> start.
# Spool B: partial prefix first (one undecided shard), then the east catch-up;
#          two batches with identical labels are frozen and only "chosen" is
#          approved, proving approvals cannot be borrowed across batches.
#
# Both scenarios target the same reserved section [112, 124) with unit_time=2.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/sample_data"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
SPOOL_A="$WORK/full.sqlite"
SPOOL_B="$WORK/partial.sqlite"

hf() { python3 -I "$ROOT/scripts/run_hf.py" --spool "$1" "${@:2}"; }

echo "== spool A: complete-prefix normal training =="
hf "$SPOOL_A" collect "$DATA/complete-prefix.jsonl"
hf "$SPOOL_A" scan "$DATA/early.json"
hf "$SPOOL_A" reserve "$DATA/night-slot.json"
hf "$SPOOL_A" stage nightly "$DATA/early.json"
hf "$SPOOL_A" approve slot-early nightly
hf "$SPOOL_A" start slot-early nightly 112
hf "$SPOOL_A" status slot-early

echo "== spool B: partial prefix leaves c undecided at cutoff 112 =="
hf "$SPOOL_B" collect "$DATA/partial-prefix.jsonl"
hf "$SPOOL_B" scan "$DATA/early.json"
hf "$SPOOL_B" reserve "$DATA/night-slot.json"
# train-now option: a two-sample batch still fits and leaves 8 verify ticks
hf "$SPOOL_B" stage available "$DATA/early.json"

echo "== catch-up arrives; cutoff 118 now has c's terminal and seal =="
hf "$SPOOL_B" collect "$DATA/east-catchup.jsonl"
hf "$SPOOL_B" scan "$DATA/later.json"
hf "$SPOOL_B" stage chosen "$DATA/later.json"
hf "$SPOOL_B" stage alternate "$DATA/later.json"
hf "$SPOOL_B" approve slot-early chosen

echo "== unapproved alternate start must fail without consuming the section =="
if hf "$SPOOL_B" start slot-early alternate 118; then
  echo "ERROR: unapproved batch was allowed to start" >&2
  exit 1
fi
hf "$SPOOL_B" status slot-early

echo "== approved chosen batch starts; replay and restart read it back =="
hf "$SPOOL_B" start slot-early chosen 118
hf "$SPOOL_B" start slot-early chosen 118
hf "$SPOOL_B" status slot-early

echo "== independent assertions over both persisted spools =="
python3 -I "$ROOT/scripts/check_workflow.py" "$SPOOL_A" "$SPOOL_B"
echo "workflow verified; scratch spools: $WORK"
