from collections import Counter
from dataclasses import dataclass

from ..sessions.service import (
    belongs,
    canonical_attempts,
    dimensions,
    pending_trace_counts,
    trace_catalog,
)
from ..watermarks.contracts import Source
from ..watermarks.service import Coverage, coverage_comparison, coverage_margin
from .contracts import Member


@dataclass(frozen=True)
class Cohort:
    query: object
    members: tuple
    gaps: tuple
    unattached: tuple
    watermarks: Coverage


def assemble(spool, request):
    prefix = spool.prefix(request.cutoff)
    starts = canonical_attempts(
        spawn for spawn in prefix.spawns if request.includes(spawn)
    )
    index = {start.origin: start for start in starts}
    ends = {}
    unattached = []
    for event in prefix.ends:
        start = index.get(event.origin)
        if start is None or not belongs(start, event):
            unattached.append(event)
        else:
            ends[event.origin] = event
    covering = Coverage(prefix.seals, request.cutoff)
    targets = {}
    members = []
    for start in starts:
        source = Source(start.origin.shard, start.origin.epoch)
        horizon = start.start + request.horizon
        targets[source] = max(targets.get(source, 0), horizon)
        members.append(
            Member(start, ends.get(start.origin), covering.through(source), horizon)
        )
    return Cohort(
        request, tuple(members), covering.gaps(targets), tuple(unattached), covering
    )


def observations(cohort):
    matched = sum(member.end is not None for member in cohort.members)
    reasons = Counter(item.code for item in cohort.unattached)
    return {
        "query": cohort.query.record(),
        "sources": cohort.watermarks.report(),
        "starts": len(cohort.members),
        "matched_terminal": matched,
        "unattached_terminal": dict(sorted(reasons.items())),
        "incomplete_sources": [gap.report() for gap in cohort.gaps],
        "input_breakdown": dimensions(member.attempt for member in cohort.members),
    }


def group_units(cohort):
    totals = Counter()
    for member in cohort.members:
        totals[member.attempt.family] += member.attempt.units
    return dict(sorted(totals.items()))


def lag_table(cohort):
    rows = []
    for member in cohort.members:
        terminal = member.end
        rows.append(
            {
                "attempt": list(member.attempt.origin.key()),
                "start_delay": member.attempt.receipt - member.attempt.start,
                "terminal_delay": (
                    terminal.receipt - terminal.event if terminal else None
                ),
                "observed_duration": member.elapsed,
            }
        )
    return rows


def describe_transit(cohort):
    starts = [member.attempt for member in cohort.members]
    matched = [member.end for member in cohort.members if member.end is not None]
    entries = trace_catalog(starts, matched)
    targets = {}
    for member in cohort.members:
        targets[member.source] = max(targets.get(member.source, 0), member.target)
    return {
        "open_attempts": pending_trace_counts(entries),
        "source_margin": coverage_margin(cohort.watermarks, targets),
        "catalog": entries,
    }


def changes(spool, before, after):
    first = assemble(spool, before)
    second = assemble(spool, after)
    left = {item.attempt.origin: item for item in first.members}
    right = {item.attempt.origin: item for item in second.members}
    updated = []
    for key in sorted(left.keys() & right.keys()):
        old, new = left[key], right[key]
        if old.end == new.end and old.sealed_through == new.sealed_through:
            continue
        updated.append(
            {
                "attempt": list(key.key()),
                "first_terminal_at": old.end.receipt if old.end else None,
                "second_terminal_at": new.end.receipt if new.end else None,
                "previous_seal": old.sealed_through,
                "next_seal": new.sealed_through,
            }
        )
    return {
        "new_members": [list(key.key()) for key in sorted(right.keys() - left.keys())],
        "removed_members": [
            list(key.key()) for key in sorted(left.keys() - right.keys())
        ],
        "updated_members": updated,
        "source_advances": coverage_comparison(first.watermarks, second.watermarks),
    }
