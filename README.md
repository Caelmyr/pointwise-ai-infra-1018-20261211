# Horizonfeed

Horizonfeed turns inference request traces into fixed-horizon labels and stages training sets for reserved compute windows.

## Local commands with Python 3.11

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m horizonfeed demo
PYTHONPATH=src python3 -m horizonfeed bench --rows 1000
PYTHONPATH=src python3 -m horizonfeed fuzz --rounds 7
scripts/evidence_workflow.sh
```

## Use a persistent spool

```sh
export PYTHONPATH=src
python3 -m horizonfeed --spool /tmp/horizon.sqlite collect sample_data/complete-prefix.jsonl
python3 -m horizonfeed --spool /tmp/horizon.sqlite scan sample_data/early.json
python3 -m horizonfeed --spool /tmp/horizon.sqlite reserve sample_data/night-slot.json
python3 -m horizonfeed --spool /tmp/horizon.sqlite stage nightly sample_data/early.json
python3 -m horizonfeed --spool /tmp/horizon.sqlite approve slot-early nightly
python3 -m horizonfeed --spool /tmp/horizon.sqlite start slot-early nightly 112
python3 -m horizonfeed --spool /tmp/horizon.sqlite status slot-early
```

`scan` only emits binary labels backed by definite observation: a visible
terminal for the exact attempt, or a same-shard/same-epoch seal covering
through `start + horizon`. Anything else is reported under `undecided` with
the collection water level and missing range, and staged batches keep those
samples out of training. `approve` binds the reserved section to one frozen
batch name and digest; `start` without that approval fails and leaves the
section open for the approved batch. The launch receipt records the fixed
`unit_time`, consumed samples and the remaining validation balance.

`scripts/evidence_workflow.sh` runs the two-spool operator scenario (full
prefix normal training, then a partial prefix with catch-up, two frozen
batches and approval isolation) and `scripts/check_workflow.py` asserts the
persisted receipts in isolated Python mode.

`serve` starts the HTTP API. See `docs/SPEC.md`.

## Container

`docker compose up --build` starts one service and retains its spool on a named volume.
