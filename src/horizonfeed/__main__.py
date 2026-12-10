import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .cohorts.contracts import Query
from .drills import shuffle_replay, timed
from .gate.service import serving
from .cohorts.service import changes
from .labels.service import compare, export_batch, fetch, inspect, stage
from .sessions.service import json_lines
from .spool.service import Spool
from .trainer.contracts import Allocation, Approval, Launch
from .trainer.service import Trainer


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def parser():
    node = argparse.ArgumentParser(prog="horizonfeed")
    node.add_argument("--spool", default="labels.sqlite")
    page = node.add_subparsers(dest="action", required=True)
    page.add_parser("collect").add_argument("events")
    page.add_parser("scan").add_argument("query")
    page.add_parser("reserve").add_argument("allocation")
    register = page.add_parser("stage")
    register.add_argument("name")
    register.add_argument("query")
    grant = page.add_parser("approve")
    grant.add_argument("allocation")
    grant.add_argument("batch")
    run = page.add_parser("start")
    run.add_argument("allocation")
    run.add_argument("batch")
    run.add_argument("at", type=int)
    page.add_parser("status").add_argument("allocation")
    page.add_parser("list-slots")
    compare_batch = page.add_parser("compare-batches")
    compare_batch.add_argument("first")
    compare_batch.add_argument("second")
    compare_scan = page.add_parser("compare-prefixes")
    compare_scan.add_argument("earlier")
    compare_scan.add_argument("later")
    estimate = page.add_parser("budget")
    estimate.add_argument("allocation")
    estimate.add_argument("batch")
    estimate.add_argument("earliest", type=int)
    page.add_parser("export").add_argument("batch")
    page.add_parser("demo").add_argument("--dir", default="sample_data")
    page.add_parser("bench").add_argument("--rows", type=int, default=1000)
    fuzz = page.add_parser("fuzz")
    fuzz.add_argument("--seed", type=int, default=836)
    fuzz.add_argument("--rounds", type=int, default=7)
    listen = page.add_parser("serve")
    listen.add_argument("--host", default="127.0.0.1")
    listen.add_argument("--port", type=int, default=8071)
    return node


def demo(files):
    root = Path(files)
    with TemporaryDirectory() as scratch:
        spool = Spool(Path(scratch) / "demo.sqlite")
        trainer = Trainer(spool)
        collect = spool.collect(json_lines(root / "complete-prefix.jsonl"))
        query = Query.read(load(root / "early.json"))
        trainer.reserve(Allocation.read(load(root / "night-slot.json")))
        frozen = stage(spool, "batch-a", query)
        grant = trainer.approve(Approval("slot-early", "batch-a"))
        started = trainer.launch(Launch("slot-early", "batch-a", 112))
        return {
            "collected": collect,
            "preview": inspect(spool, query),
            "batch": frozen,
            "approval": grant,
            "launched": started,
        }


def execute(args):
    if args.action == "demo":
        return demo(args.dir)
    if args.action == "bench":
        if not 1 <= args.rows <= 300000:
            raise ValueError("rows must be within [1, 300000]")
        return timed(args.rows)
    if args.action == "fuzz":
        if not 1 <= args.rounds <= 1000:
            raise ValueError("rounds must be within [1, 1000]")
        return shuffle_replay(args.rounds, args.seed)
    spool = Spool(args.spool)
    trainer = Trainer(spool)
    if args.action == "collect":
        return spool.collect(json_lines(args.events))
    if args.action == "scan":
        return inspect(spool, Query.read(load(args.query)))
    if args.action == "stage":
        return stage(spool, args.name, Query.read(load(args.query)))
    if args.action == "reserve":
        return trainer.reserve(Allocation.read(load(args.allocation)))
    if args.action == "approve":
        return trainer.approve(Approval(args.allocation, args.batch))
    if args.action == "start":
        return trainer.launch(Launch(args.allocation, args.batch, args.at))
    if args.action == "list-slots":
        return {"allocations": trainer.allocations()}
    if args.action == "compare-batches":
        older = fetch(spool, args.first)
        newer = fetch(spool, args.second)
        return {"older": older.name, "newer": newer.name, **compare(newer, older)}
    if args.action == "compare-prefixes":
        earlier = Query.read(load(args.earlier))
        later = Query.read(load(args.later))
        if later.cutoff < earlier.cutoff:
            raise ValueError("later receipt cutoff precedes earlier cutoff")
        return changes(spool, earlier, later)
    if args.action == "budget":
        from .sessions.contracts import label, tick

        return trainer.budget(
            label(args.allocation, "allocation"),
            label(args.batch, "batch"),
            tick(args.earliest, "earliest launch"),
        )
    if args.action == "export":
        import sys

        export_batch(fetch(spool, args.batch), sys.stdout)
        return None
    if args.action == "status":
        return trainer.status(args.allocation)
    serving(spool, (args.host, args.port))


def main():
    command = parser()
    try:
        value = execute(command.parse_args())
    except (ValueError, LookupError, OSError) as exc:
        command.exit(2, json.dumps({"error": str(exc)}) + "\n")
    if value is not None:
        print(json.dumps(value, sort_keys=True))


if __name__ == "__main__":
    main()
