from collections import defaultdict
from ..cohorts.service import (
    assemble,
    describe_transit,
    group_units,
    lag_table,
    observations,
)
from .contracts import Example, Mix, TrainBatch, Undecided


def evidence_verdicts(cohort):
    """Split cohort members into evidence-backed examples and open prefixes.

    A binary result is emitted only when observation already proves it:

    * a visible terminal attached to the exact attempt decides the label,
      including a terminal whose event equals ``start + horizon`` (on time);
    * without a terminal, the same shard and producer epoch must have sealed
      the inclusive event-time prefix through ``start + horizon`` before the
      missing terminal can be read as a negative (0);
    * every other attempt stays undecided, carrying the current collection
      water level and the exact range still missing evidence.
    """
    examples = []
    undecided = []
    for member in cohort.members:
        record = member.attempt
        identity = record.origin.key()
        terminal = member.end
        if terminal is not None:
            on_time = terminal.code == "ok" and terminal.event <= member.target
            examples.append(
                Example(identity, record.family, record.units, int(on_time))
            )
            continue
        watermark = member.sealed_through
        if watermark is not None and watermark >= member.target:
            examples.append(Example(identity, record.family, record.units, 0))
            continue
        undecided.append(
            Undecided(
                identity,
                record.family,
                record.units,
                member.target,
                watermark,
                None if watermark is None else watermark + 1,
                member.target,
            )
        )
    return tuple(examples), tuple(undecided)


def terminal_labels(cohort):
    examples, _ = evidence_verdicts(cohort)
    return examples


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
    examples, undecided = evidence_verdicts(cohort)
    return {
        "collection": observations(cohort),
        "labels": [row.record() for row in examples],
        "undecided": [row.record() for row in undecided],
        "evidence": {
            "decided": len(examples),
            "undecided": len(undecided),
            "excluded_units": sum(row.units for row in undecided),
        },
        "distribution": distribution(examples),
        "input_units": group_units(cohort),
        "catalog": describe_transit(cohort),
        "weighted_mix": unit_mix(examples),
        "transit": lag_table(cohort),
    }


def stage(spool, batch_name, query):
    selected = assemble(spool, query)
    examples, undecided = evidence_verdicts(selected)
    report = TrainBatch(batch_name, query.record(), examples, undecided)
    digest = spool.document("staged", batch_name, report.record())
    return {
        "batch": batch_name,
        "digest": digest,
        "decided": len(examples),
        "undecided": len(undecided),
        **distribution(examples),
    }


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
