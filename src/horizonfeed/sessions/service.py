from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from .contracts import End, Spawn, select_fields


class DivergentTrace(ValueError):
    """An attempt identity was replayed with divergent source fields."""


def frame(raw):
    select_fields(raw, ("type", "item"))
    category = raw["type"]
    if category == "start":
        return Spawn.read(raw["item"])
    if category == "end":
        return End.read(raw["item"])
    raise ValueError("unexpected trace message type")


def json_lines(file):
    path = Path(file)
    with path.open(encoding="utf8") as stream:
        for number, text in enumerate(stream, 1):
            if not text.strip():
                continue
            try:
                yield json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path.name}:{number}: {exc.msg}") from exc


def belongs(spawn, end):
    return spawn.origin == end.origin and spawn.start <= end.event


def merge_replay(first, second):
    if type(first) is not type(second) or first.origin != second.origin:
        raise ValueError("cannot merge different trace event keys")
    transport_normalized = replace(first, receipt=second.receipt)
    if transport_normalized != second:
        raise DivergentTrace(f"divergent event {first.origin.key()}")
    return first if first.receipt <= second.receipt else second


def dimensions(spawns):
    buckets = Counter((item.family, item.origin.shard) for item in spawns)
    return [
        {"family": family, "shard": shard, "attempts": count}
        for (family, shard), count in sorted(buckets.items())
    ]


def canonical_attempts(spawns):
    grouped = {}
    for item in spawns:
        original = grouped.get(item.origin)
        grouped[item.origin] = (
            item if original is None else merge_replay(original, item)
        )
    return tuple(grouped[key] for key in sorted(grouped))


def collect_codes(ends):
    tally = Counter(row.code for row in ends)
    return {name: tally[name] for name in ("ok", "failed", "aborted")}


def trace_catalog(starts, ends):
    handles = {}
    for start in canonical_attempts(starts):
        handles[start.origin] = {
            "origin": list(start.origin.key()),
            "attempt_start": start.start,
            "elapsed": None,
            "source_terminal": None,
            "family": start.family,
            "received": start.receipt,
        }
    for event in ends:
        if event.origin not in handles:
            continue
        summary = handles[event.origin]
        if event.event < summary["attempt_start"]:
            continue
        summary["source_terminal"] = event.code
        summary["elapsed"] = event.event - summary["attempt_start"]
        summary["received"] = max(event.receipt, summary["received"])
    return tuple(handles[key] for key in sorted(handles))


def pending_trace_counts(catalog):
    output = Counter()
    for item in catalog:
        if item["source_terminal"] is None:
            output[item["family"]] += 1
    return dict(sorted(output.items()))
