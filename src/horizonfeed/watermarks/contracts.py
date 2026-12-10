from dataclasses import asdict, dataclass
from ..sessions.contracts import label, select_fields, tick


@dataclass(frozen=True, order=True)
class Source:
    shard: str
    epoch: str

    def __post_init__(self):
        label(self.shard, "watermark shard")
        label(self.epoch, "watermark epoch")


@dataclass(frozen=True)
class Seal:
    source: Source
    covered: int
    receipt: int
    sequence: int

    def __post_init__(self):
        tick(self.covered, "sealed event tick")
        tick(self.receipt, "receipt time", self.covered)
        tick(self.sequence, "seal sequence", 1)

    @classmethod
    def read(cls, row):
        select_fields(row, ("shard", "epoch", "covered", "receipt", "sequence"))
        return cls(
            Source(row["shard"], row["epoch"]),
            row["covered"],
            row["receipt"],
            row["sequence"],
        )

    def document(self):
        output = asdict(self)
        output.update(output.pop("source"))
        return output

    def key(self):
        return self.source.shard, self.source.epoch, self.sequence


@dataclass(frozen=True)
class Gap:
    source: Source
    coverage: int | None
    target: int

    def __post_init__(self):
        tick(self.target, "target")
        if self.coverage is not None:
            tick(self.coverage, "coverage")
            if self.coverage >= self.target:
                raise ValueError("a completed prefix has no gap")

    def report(self):
        return {
            "shard": self.source.shard,
            "epoch": self.source.epoch,
            "covered": self.coverage,
            "need_through": self.target,
        }
