from dataclasses import asdict, dataclass
from ..sessions.contracts import End, Spawn, label, select_fields, tick
from ..watermarks.contracts import Source


@dataclass(frozen=True)
class Query:
    cohort: str
    begin: int
    until: int
    horizon: int
    cutoff: int
    families: tuple = ()

    def __post_init__(self):
        label(self.cohort, "cohort")
        tick(self.begin, "first start")
        tick(self.until, "end of starts", self.begin + 1)
        tick(self.horizon, "horizon", 1, 2**28)
        tick(self.cutoff, "receipt cutoff", self.until)
        for name in self.families:
            label(name, "model family")
        if len(set(self.families)) != len(self.families):
            raise ValueError("model families must not repeat")

    @classmethod
    def read(cls, raw):
        select_fields(
            raw, ("cohort", "begin", "until", "horizon", "cutoff"), ("families",)
        )
        filters = raw.get("families", [])
        if not isinstance(filters, list) or any(
            not isinstance(name, str) for name in filters
        ):
            raise ValueError("families must be an array of names")
        return cls(**{**raw, "families": tuple(sorted(filters))})

    def record(self):
        body = asdict(self)
        body["families"] = list(self.families)
        return body

    def includes(self, event):
        return (
            self.begin <= event.start < self.until
            and event.receipt < self.cutoff
            and (not self.families or event.family in self.families)
        )


@dataclass(frozen=True)
class Member:
    attempt: Spawn
    end: End | None
    sealed_through: int | None
    target: int

    @property
    def source(self):
        origin = self.attempt.origin
        return Source(origin.shard, origin.epoch)

    @property
    def elapsed(self):
        if self.end is None:
            return None
        return self.end.event - self.attempt.start

    def record(self):
        return {
            "attempt": self.attempt.document(),
            "finish": self.end.document() if self.end else None,
            "sealed_through": self.sealed_through,
            "target": self.target,
        }
