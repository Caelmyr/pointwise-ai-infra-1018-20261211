"""Assert the final persisted state produced by scripts/evidence_workflow.sh.

Usage: python3 -I check_workflow.py SPOOL_A SPOOL_B
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from horizonfeed.labels.service import fetch, inspect
from horizonfeed.cohorts.contracts import Query
from horizonfeed.spool.service import Spool
from horizonfeed.trainer.service import Trainer

EARLY = Query("night", 100, 101, 10, 112)
LATER = Query("night", 100, 101, 10, 118)


def labels(view):
    return {tuple(row["key"]): row["outcome"] for row in view["labels"]}


def check_full(path):
    spool = Spool(path)
    worker = Trainer(spool)
    view = inspect(spool, EARLY)
    assert view["undecided"] == [], "full prefix must have no undecided samples"
    assert labels(view) == {
        ("a", "w", "now", 1): 1,
        ("b", "w", "now", 1): 0,
        ("c", "e", "now", 1): 0,
    }
    status = worker.status("slot-early")
    assert status["approval"]["batch"] == "nightly"
    launch = status["launch"]
    assert launch is not None, "normal training run must be launched"
    assert launch["batch"] == "nightly"
    assert launch["started"] == 112
    assert launch["unit_time"] == 2
    assert launch["example_count"] == 3
    assert launch["training_ends"] == 118
    assert launch["verify_ticks"] == 6
    assert launch["verify_examples"] == 3
    print("spool A OK:", launch["example_count"], "samples,",
          launch["verify_ticks"], "validation ticks")


def check_partial(path):
    spool = Spool(path)
    worker = Trainer(spool)

    # the 112 view still hides the late catch-up: c stays undecided
    early = inspect(spool, EARLY)
    assert labels(early) == {
        ("a", "w", "now", 1): 1,
        ("b", "w", "now", 1): 0,
    }
    (gap,) = early["undecided"]
    assert gap["key"] == ["c", "e", "now", 1]
    assert gap["sealed_through"] == 106
    assert (gap["missing_from"], gap["missing_through"]) == (107, 110)

    # train-now batch contains only the two evidence-backed samples
    available = fetch(spool, "available")
    assert [row.key for row in available.examples] == [
        ("a", "w", "now", 1),
        ("b", "w", "now", 1),
    ]
    assert [row.key for row in available.undecided] == [("c", "e", "now", 1)]

    # 118 view decides c via its own shard/epoch seal and terminal
    later = inspect(spool, LATER)
    assert later["undecided"] == []
    assert labels(later) == {
        ("a", "w", "now", 1): 1,
        ("b", "w", "now", 1): 0,
        ("c", "e", "now", 1): 1,
    }

    chosen = fetch(spool, "chosen")
    alternate = fetch(spool, "alternate")
    assert [row.record() for row in chosen.examples] == [
        row.record() for row in alternate.examples
    ], "both frozen batches carry identical labels"

    status = worker.status("slot-early")
    assert status["approval"]["batch"] == "chosen"
    assert status["approval"]["batch_digest"] == worker.describe_batch(
        "chosen"
    )["digest"]
    launch = status["launch"]
    assert launch is not None and launch["batch"] == "chosen"
    assert launch["started"] == 118
    assert launch["example_count"] == 3
    assert [row["outcome"] for row in launch["examples"]] == [1, 0, 1]
    assert launch["training_ends"] == 124
    assert launch["verify_ticks"] == 0
    assert launch["verify_examples"] == 0

    # the rejected alternate never claimed the section
    catalog = {row["key"]: row for row in worker.allocations()}
    assert catalog["slot-early"]["state"] == "claimed"
    assert catalog["slot-early"]["batch"] == "chosen"
    print("spool B OK: chosen launched with 3 samples,",
          "alternate rejected, 0 validation ticks")


def main(argv):
    if len(argv) != 3:
        raise SystemExit("usage: check_workflow.py SPOOL_A SPOOL_B")
    check_full(argv[1])
    check_partial(argv[2])


if __name__ == "__main__":
    main(sys.argv)
