from dataclasses import asdict, dataclass
from ..sessions.contracts import label, select_fields, tick


@dataclass(frozen=True)
class Allocation:
    key: str
    starts: int
    stops: int
    unit_time: int
    minimum: int = 1

    def __post_init__(self):
        label(self.key, "compute allocation")
        tick(self.starts, "allocation start")
        tick(self.stops, "allocation end", self.starts + 1)
        tick(self.unit_time, "ticks per example", 1, self.stops - self.starts)
        tick(
            self.minimum,
            "minimum examples",
            1,
            (self.stops - self.starts) // self.unit_time,
        )

    @classmethod
    def read(cls, data):
        return cls(
            **select_fields(data, ("key", "starts", "stops", "unit_time"), ("minimum",))
        )

    def record(self):
        return asdict(self)

    def propose(self, moment, count):
        tick(moment, "launch time", self.starts, self.stops - 1)
        tick(count, "example count", self.minimum)
        end = moment + count * self.unit_time
        if end > self.stops:
            raise ValueError("batch exceeds remaining trainer allocation")
        return end


@dataclass(frozen=True)
class Launch:
    key: str
    batch: str
    at: int

    def __post_init__(self):
        label(self.key, "compute allocation")
        label(self.batch, "training batch")
        tick(self.at, "launch time")

    @classmethod
    def read(cls, data):
        return cls(**select_fields(data, ("key", "batch", "at")))


@dataclass(frozen=True)
class Receipt:
    key: str
    started: int
    batch: str
    batch_digest: str
    examples: tuple
    training_ends: int
    allocation_ends: int

    @property
    def verify_ticks(self):
        return self.allocation_ends - self.training_ends

    def record(self):
        return {
            "allocation": self.key,
            "started": self.started,
            "batch": self.batch,
            "batch_digest": self.batch_digest,
            "examples": [row.record() for row in self.examples],
            "training_ends": self.training_ends,
            "allocation_ends": self.allocation_ends,
            "verify_ticks": self.verify_ticks,
        }
