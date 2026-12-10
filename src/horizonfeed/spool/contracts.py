from dataclasses import dataclass
import hashlib
import json


SQL = """
CREATE TABLE IF NOT EXISTS events(
  kind TEXT NOT NULL,
  trace TEXT NOT NULL,
  shard TEXT NOT NULL,
  epoch TEXT NOT NULL,
  attempt INTEGER NOT NULL,
  receipt INTEGER NOT NULL,
  payload TEXT NOT NULL,
  PRIMARY KEY(kind,trace,shard,epoch,attempt)
);
CREATE INDEX IF NOT EXISTS events_cut ON events(kind,receipt);
CREATE TABLE IF NOT EXISTS progress(
  shard TEXT NOT NULL,
  epoch TEXT NOT NULL,
  serial INTEGER NOT NULL,
  receipt INTEGER NOT NULL,
  payload TEXT NOT NULL,
  PRIMARY KEY(shard,epoch,serial)
);
CREATE INDEX IF NOT EXISTS progress_cut ON progress(receipt);
CREATE TABLE IF NOT EXISTS staged(
  name TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS slices(
  key TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS launches(
  slice_key TEXT PRIMARY KEY REFERENCES slices(key),
  batch TEXT NOT NULL REFERENCES staged(name),
  digest TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals(
  slice_key TEXT PRIMARY KEY REFERENCES slices(key),
  batch TEXT NOT NULL REFERENCES staged(name),
  digest TEXT NOT NULL, payload TEXT NOT NULL
);
"""


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False)


def digest(obj):
    return hashlib.blake2s(encode(obj).encode()).hexdigest()


def read_doc(record):
    if record is None:
        raise LookupError("document has not been recorded")
    checksum, body = record
    item = json.loads(body)
    if digest(item) != checksum:
        raise ValueError("damaged spool document")
    return item


@dataclass(frozen=True)
class Prefix:
    spawns: tuple
    ends: tuple
    seals: tuple
