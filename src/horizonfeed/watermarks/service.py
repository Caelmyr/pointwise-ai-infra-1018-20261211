from collections import defaultdict
from dataclasses import replace
from .contracts import Gap, Seal, Source
from ..sessions.contracts import tick


class SealConflict(ValueError):
    """A source sequenced two different horizons at the same position."""


def reconcile(previous, current):
    if previous.key() != current.key():
        raise ValueError("cannot reconcile independent watermarks")
    if previous.covered != current.covered:
        raise SealConflict(f"changed coverage at {current.key()}")
    return replace(previous, receipt=min(previous.receipt, current.receipt))


class Coverage:
    def __init__(self, seals, cutoff):
        tick(cutoff, "watermark cutoff")
        visible = {}
        for seal in seals:
            if seal.receipt >= cutoff:
                continue
            key = seal.key()
            if key in visible:
                seal = reconcile(visible[key], seal)
            visible[key] = seal
        self._sources = defaultdict(list)
        for key in sorted(visible):
            seal = visible[key]
            chain = self._sources[seal.source]
            if chain and seal.covered < chain[-1].covered:
                raise ValueError(f"seal regressed at {seal.key()}")
            chain.append(seal)

    def through(self, source):
        chain = self._sources.get(source)
        return chain[-1].covered if chain else None

    def gaps(self, targets):
        output = []
        for source, target in sorted(targets.items()):
            current = self.through(source)
            if current is None or current < target:
                output.append(Gap(source, current, target))
        return tuple(output)

    def report(self):
        return [chain[-1].document() for _, chain in sorted(self._sources.items())]

    def audit(self, shard, epoch):
        source = Source(shard, epoch)
        chain = self._sources.get(source, [])
        advances = []
        for previous, later in zip(chain, chain[1:]):
            advances.append(
                {
                    "from_sequence": previous.sequence,
                    "to_sequence": later.sequence,
                    "coverage_delta": later.covered - previous.covered,
                    "arrival_delta": later.receipt - previous.receipt,
                }
            )
        return advances


def decode(raw):
    if (
        not isinstance(raw, dict)
        or raw.keys() != {"type", "item"}
        or raw["type"] != "seal"
    ):
        raise ValueError("expected a seal envelope")
    return Seal.read(raw["item"])


def coverage_comparison(before, after):
    def sources(coverage):
        return {
            Source(item["shard"], item["epoch"]): item["covered"]
            for item in coverage.report()
        }

    original = sources(before)
    incoming = sources(after)
    result = []
    for source in sorted(original.keys() | incoming.keys()):
        left = original.get(source)
        right = incoming.get(source)
        if left == right:
            continue
        if left is None:
            status = "first-visible"
        elif right is None:
            status = "outside-later-view"
        else:
            status = "advanced" if right > left else "changed"
        result.append(
            {
                "shard": source.shard,
                "epoch": source.epoch,
                "earlier": left,
                "later": right,
                "status": status,
                "change": (
                    right - left if left is not None and right is not None else None
                ),
            }
        )
    return result


def coverage_margin(coverage, cohort):
    regions = []
    for raw in coverage.report():
        horizon = cohort.get(Source(raw["shard"], raw["epoch"]))
        if horizon is None:
            continue
        balance = raw["covered"] - horizon
        regions.append(
            {
                "shard": raw["shard"],
                "epoch": raw["epoch"],
                "sealed_ticks_remaining": balance if balance >= 0 else None,
                "ticks_without_seal": -balance if balance < 0 else 0,
            }
        )
    return regions
