# Horizonfeed

Horizonfeed turns inference request traces into fixed-horizon labels and stages training sets for reserved compute windows.

## Local commands with Python 3.11

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m horizonfeed demo
PYTHONPATH=src python3 -m horizonfeed bench --rows 1000
PYTHONPATH=src python3 -m horizonfeed fuzz --rounds 7
```

## Use a persistent spool

```sh
export PYTHONPATH=src
python3 -m horizonfeed --spool /tmp/horizon.sqlite collect sample_data/complete-prefix.jsonl
python3 -m horizonfeed --spool /tmp/horizon.sqlite scan sample_data/early.json
python3 -m horizonfeed --spool /tmp/horizon.sqlite reserve sample_data/night-slot.json
python3 -m horizonfeed --spool /tmp/horizon.sqlite stage nightly sample_data/early.json
python3 -m horizonfeed --spool /tmp/horizon.sqlite start slot-early nightly 112
python3 -m horizonfeed --spool /tmp/horizon.sqlite status slot-early
```

`serve` starts the HTTP API. See `docs/SPEC.md`.

## Container

`docker compose up --build` starts one service and retains its spool on a named volume.
