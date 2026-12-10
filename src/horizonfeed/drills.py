from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from .cohorts.contracts import Query
from .labels.service import inspect
from .spool.service import Spool


def synthetic(count, seed):
    gen = Random(seed)
    for index in range(count):
        key = dict(
            trace=f"seq-{index}", shard=f"replica-{index%4}", epoch="load", attempt=1
        )
        yield {
            "type": "start",
            "item": dict(key, start=index, receipt=index + 1, family="llm", units=4),
        }
        if gen.randrange(5):
            event = index + gen.randrange(1, 40)
            yield {
                "type": "end",
                "item": dict(key, event=event, receipt=event + 1, code="ok"),
            }
    for replica in range(4):
        yield {
            "type": "seal",
            "item": dict(
                shard=f"replica-{replica}",
                epoch="load",
                covered=count + 39,
                receipt=count + 40,
                sequence=1,
            ),
        }


def timed(rows):
    with TemporaryDirectory() as scratch:
        store = Spool(Path(scratch) / "trainer.sqlite")
        store.collect(synthetic(rows, 1889))
        request = Query("bench", 0, rows, 20, rows + 50)
        latencies = []
        tracemalloc.start()
        try:
            for _ in range(5):
                start = perf_counter()
                result = inspect(store, request)
                latencies.append(perf_counter() - start)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    return {
        "rows": rows,
        "scanned": result["collection"]["starts"],
        "attempts_per_second": rows * len(latencies) / sum(latencies),
        "p95_ms": max(latencies) * 1000,
        "peak_bytes": peak,
    }


def shuffle_replay(rounds, seed):
    rng = Random(seed)
    with TemporaryDirectory() as scratch:
        for index in range(rounds):
            count = rng.randrange(1, 50)
            sample = list(synthetic(count, seed + index))
            store = Spool(Path(scratch) / f"round-{index}.sqlite")
            store.collect(sample)
            sweep = Query("test", 0, count, 20, count + 50)
            expected = inspect(store, sweep)
            rng.shuffle(sample)
            splice = rng.randrange(len(sample))
            store.collect(sample[:splice])
            store.collect(sample[splice:])
            if inspect(store, sweep) != expected:
                raise AssertionError(
                    f"replay changed label state on round {index}, seed {seed}"
                )
    return {"rounds": rounds, "seed": seed, "equal_labels": True}
