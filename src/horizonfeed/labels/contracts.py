from dataclasses import asdict, dataclass
from fractions import Fraction

from ..sessions.contracts import Attempt, label, select_fields, tick


@dataclass(frozen=True)
class Example:
    key: tuple
    family: str
    units: int
    outcome: int

    def __post_init__(self):
        Attempt(*self.key)
        label(self.family, "model family")
        tick(self.units, "request units", 1, 8192)
        tick(self.outcome, "binary outcome", 0, 1)

    def record(self):
        data = asdict(self)
        data["key"] = list(self.key)
        return data

    @classmethod
    def read(cls, data):
        select_fields(data, ("key", "family", "units", "outcome"))
        if not isinstance(data["key"], list) or len(data["key"]) != 4:
            raise ValueError("example requires a full attempt identity")
        return cls(tuple(data["key"]), data["family"], data["units"], data["outcome"])


@dataclass(frozen=True)
class Mix:
    positive: int = 0
    negative: int = 0
    units: int = 0

    def update(self, example):
        return Mix(
            self.positive + int(example.outcome == 1),
            self.negative + int(example.outcome == 0),
            self.units + example.units,
        )

    @property
    def count(self):
        return self.positive + self.negative

    @property
    def positive_rate(self):
        if self.count == 0:
            return None
        rate = Fraction(self.positive, self.count)
        return {"numerator": rate.numerator, "denominator": rate.denominator}

    def record(self):
        return {
            **asdict(self),
            "count": self.count,
            "positive_rate": self.positive_rate,
        }


@dataclass(frozen=True)
class TrainBatch:
    name: str
    cohort: dict
    examples: tuple

    def __post_init__(self):
        label(self.name, "training batch")
        if tuple(sorted({row.key for row in self.examples})) != tuple(
            row.key for row in self.examples
        ):
            raise ValueError("examples must be unique and sorted")

    @classmethod
    def read(cls, raw):
        select_fields(raw, ("name", "cohort", "examples"))
        if not isinstance(raw["examples"], list) or not isinstance(raw["cohort"], dict):
            raise ValueError("invalid training batch contents")
        return cls(
            raw["name"], raw["cohort"], tuple(map(Example.read, raw["examples"]))
        )

    def record(self):
        return {
            "name": self.name,
            "cohort": self.cohort,
            "examples": [row.record() for row in self.examples],
        }
