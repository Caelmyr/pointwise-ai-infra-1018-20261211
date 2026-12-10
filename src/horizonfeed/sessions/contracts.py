import re
from dataclasses import asdict, dataclass

KEY = re.compile(r"[a-z0-9][a-z0-9._-]{0,47}\Z")


def label(value, field):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError(f"invalid {field}")
    return value


def tick(value, field, lower=0, upper=2**52):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{field} must be an integer between {lower} and {upper}")
    return value


def select_fields(raw, essential, allowed=()):
    if not isinstance(raw, dict):
        raise ValueError("request must be an object")
    if not set(essential) <= raw.keys() or raw.keys() - set(essential) - set(allowed):
        raise ValueError(f"unexpected fields for {', '.join(essential)}")
    return raw


@dataclass(frozen=True, order=True)
class Attempt:
    trace: str
    shard: str
    epoch: str
    attempt: int

    def __post_init__(self):
        label(self.trace, "trace")
        label(self.shard, "log shard")
        label(self.epoch, "producer epoch")
        tick(self.attempt, "attempt number", 1)

    def key(self):
        return self.trace, self.shard, self.epoch, self.attempt

    @classmethod
    def split(cls, row):
        keys = ("trace", "shard", "epoch", "attempt")
        return cls(*(row[key] for key in keys)), {
            key: value for key, value in row.items() if key not in keys
        }


_ATTEMPT = ("trace", "shard", "epoch", "attempt")


@dataclass(frozen=True)
class Spawn:
    origin: Attempt
    start: int
    receipt: int
    family: str
    units: int

    def __post_init__(self):
        tick(self.start, "server start")
        tick(self.receipt, "receipt time", self.start)
        label(self.family, "model family")
        tick(self.units, "request units", 1, 8192)

    @classmethod
    def read(cls, raw):
        select_fields(raw, (*_ATTEMPT, "start", "receipt", "family", "units"))
        origin, other = Attempt.split(raw)
        return cls(origin, **other)

    def document(self):
        result = asdict(self)
        result.update(result.pop("origin"))
        return result


@dataclass(frozen=True)
class End:
    origin: Attempt
    event: int
    receipt: int
    code: str

    def __post_init__(self):
        tick(self.event, "finish time")
        tick(self.receipt, "receipt time", self.event)
        if self.code not in ("ok", "aborted", "failed"):
            raise ValueError("unknown terminal code")

    @classmethod
    def read(cls, raw):
        select_fields(raw, (*_ATTEMPT, "event", "receipt", "code"))
        origin, other = Attempt.split(raw)
        return cls(origin, **other)

    def document(self):
        result = asdict(self)
        result.update(result.pop("origin"))
        return result
