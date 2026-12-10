from dataclasses import asdict, dataclass
from fractions import Fraction

from ..sessions.contracts import Attempt, label, select_fields, tick

UNSEALED_REASON = "unsealed-horizon-prefix"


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
class Undecided:
    """An attempt whose binary label has no observational support yet."""

    key: tuple
    family: str
    units: int
    target: int
    sealed_through: int | None
    missing_from: int | None
    missing_through: int

    def __post_init__(self):
        Attempt(*self.key)
        label(self.family, "model family")
        tick(self.units, "request units", 1, 8192)
        tick(self.target, "horizon target")
        tick(self.missing_through, "missing range end")
        if self.sealed_through is None:
            if self.missing_from is not None:
                raise ValueError("missing range must stay open without a watermark")
        else:
            tick(self.sealed_through, "sealed water level")
            if self.sealed_through >= self.target:
                raise ValueError("a fully sealed horizon is decided, not undecided")
            if self.missing_from != self.sealed_through + 1:
                raise ValueError("missing range must start one tick past the seal")
        if self.missing_through != self.target:
            raise ValueError("missing range must end at the horizon target")

    def record(self):
        return {
            "key": list(self.key),
            "family": self.family,
            "units": self.units,
            "target": self.target,
            "sealed_through": self.sealed_through,
            "missing_from": self.missing_from,
            "missing_through": self.missing_through,
            "reason": UNSEALED_REASON,
        }

    @classmethod
    def read(cls, data):
        select_fields(
            data,
            (
                "key",
                "family",
                "units",
                "target",
                "sealed_through",
                "missing_from",
                "missing_through",
                "reason",
            ),
        )
        if data["reason"] != UNSEALED_REASON:
            raise ValueError("unknown undecided reason")
        if not isinstance(data["key"], list) or len(data["key"]) != 4:
            raise ValueError("undecided entry requires a full attempt identity")
        return cls(
            tuple(data["key"]),
            data["family"],
            data["units"],
            data["target"],
            data["sealed_through"],
            data["missing_from"],
            data["missing_through"],
        )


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
    undecided: tuple = ()

    def __post_init__(self):
        label(self.name, "training batch")
        example_keys = tuple(row.key for row in self.examples)
        if tuple(sorted(set(example_keys))) != example_keys:
            raise ValueError("examples must be unique and sorted")
        pending_keys = tuple(row.key for row in self.undecided)
        if tuple(sorted(set(pending_keys))) != pending_keys:
            raise ValueError("undecided entries must be unique and sorted")
        if set(example_keys) & set(pending_keys):
            raise ValueError("undecided entries must stay outside the training examples")

    @classmethod
    def read(cls, raw):
        select_fields(raw, ("name", "cohort", "examples"), ("undecided",))
        if not isinstance(raw["examples"], list) or not isinstance(raw["cohort"], dict):
            raise ValueError("invalid training batch contents")
        pending = raw.get("undecided", [])
        if not isinstance(pending, list):
            raise ValueError("undecided batch contents must be a list")
        return cls(
            raw["name"],
            raw["cohort"],
            tuple(map(Example.read, raw["examples"])),
            tuple(map(Undecided.read, pending)),
        )

    def record(self):
        return {
            "name": self.name,
            "cohort": self.cohort,
            "examples": [row.record() for row in self.examples],
            "undecided": [row.record() for row in self.undecided],
        }
