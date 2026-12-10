from collections import defaultdict
from ..cohorts.service import (
    assemble,
    describe_transit,
    group_units,
    lag_table,
    observations,
)
from .contracts import Example, Mix, TrainBatch


def terminal_labels(cohort):
    examples = []
    for member in cohort.members:
        record = member.attempt
        finished_in_time = (
            member.end is not None
            and member.end.code == "ok"
            and member.end.event <= member.target
        )
        examples.append(
            Example(
                record.origin.key(), record.family, record.units, int(finished_in_time)
            )
        )
    return tuple(examples)


def distribution(examples):
    global_mix = Mix()
    by_model = defaultdict(Mix)
    for item in examples:
        global_mix = global_mix.update(item)
        by_model[item.family] = by_model[item.family].update(item)
    return {
        "combined": global_mix.record(),
        "families": {family: mix.record() for family, mix in sorted(by_model.items())},
    }


def inspect(spool, query):
    cohort = assemble(spool, query)
    examples = terminal_labels(cohort)
    return {
        "collection": observations(cohort),
        "labels": [row.record() for row in examples],
        "distribution": distribution(examples),
        "input_units": group_units(cohort),
        "catalog": describe_transit(cohort),
        "weighted_mix": unit_mix(examples),
        "transit": lag_table(cohort),
    }


def stage(spool, batch_name, query):
    selected = assemble(spool, query)
    report = TrainBatch(batch_name, query.record(), terminal_labels(selected))
    digest = spool.document("staged", batch_name, report.record())
    return {"batch": batch_name, "digest": digest, **distribution(report.examples)}


def fetch(spool, batch_name, conn=None):
    snapshot = spool.document("staged", batch_name, conn=conn)
    return TrainBatch.read(snapshot)


def compare(current, prior):
    new = {item.key: item for item in current.examples}
    old = {item.key: item for item in prior.examples}
    changes = []
    for key in sorted(new.keys() & old.keys()):
        before, after = old[key], new[key]
        if before != after:
            changes.append(
                {"key": list(key), "old": before.record(), "new": after.record()}
            )
    return {
        "introduced": [list(key) for key in sorted(new.keys() - old.keys())],
        "removed": [list(key) for key in sorted(old.keys() - new.keys())],
        "changed": changes,
    }


def export_batch(batch, stream):
    import csv

    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        (
            "batch",
            "request",
            "shard",
            "epoch",
            "attempt",
            "family",
            "units",
            "completion",
        )
    )
    for row in batch.examples:
        writer.writerow((batch.name, *row.key, row.family, row.units, row.outcome))


def unit_mix(examples):
    from fractions import Fraction

    positives = sum(item.units for item in examples if item.outcome == 1)
    total = sum(item.units for item in examples)
    weight = Fraction(positives, total) if total else None
    return {
        "positive_units": positives,
        "negative_units": total - positives,
        "unit_fraction": (
            dict(numerator=weight.numerator, denominator=weight.denominator)
            if weight is not None
            else None
        ),
    }


def family_examples(batch, family):
    selected = tuple(row for row in batch.examples if row.family == family)
    return {
        "batch": batch.name,
        "family": family,
        "examples": [row.record() for row in selected],
        "mix": distribution(selected)["combined"],
        "weights": unit_mix(selected),
    }
