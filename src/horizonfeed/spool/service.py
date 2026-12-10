from contextlib import closing, contextmanager
import json
import sqlite3

from ..sessions.contracts import End, Spawn
from ..sessions.service import frame, merge_replay
from ..watermarks.contracts import Seal
from ..watermarks.service import decode, reconcile
from .contracts import Prefix, SQL, digest, encode, read_doc


class Spool:
    def __init__(self, file):
        self.file = str(file)
        with closing(self.connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SQL)

    def connect(self):
        conn = sqlite3.connect(self.file, timeout=4, isolation_level=None)
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def batch(self, write=False):
        with closing(self.connect()) as conn:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    def collect(self, envelopes):
        counts = {"start": 0, "end": 0, "seal": 0}
        with self.batch(write=True) as conn:
            for raw in envelopes:
                if isinstance(raw, dict) and raw.get("type") == "seal":
                    self._seal(conn, decode(raw))
                    counts["seal"] += 1
                else:
                    item = frame(raw)
                    key = "start" if isinstance(item, Spawn) else "end"
                    self._event(conn, key, item)
                    counts[key] += 1
        return counts

    def _event(self, conn, kind, item):
        identity = (kind, *item.origin.key())
        source = conn.execute(
            """SELECT payload FROM events
                                 WHERE kind=? AND trace=? AND shard=? AND epoch=? AND attempt=?""",
            identity,
        ).fetchone()
        if source:
            item = merge_replay(type(item).read(json.loads(source[0])), item)
        conn.execute(
            "INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?)",
            (*identity, item.receipt, encode(item.document())),
        )

    def _seal(self, conn, seal):
        key = seal.key()
        raw = conn.execute(
            "SELECT payload FROM progress WHERE shard=? AND epoch=? AND serial=?", key
        ).fetchone()
        if raw:
            seal = reconcile(Seal.read(json.loads(raw[0])), seal)
        conn.execute(
            "INSERT OR REPLACE INTO progress VALUES (?,?,?,?,?)",
            (*key, seal.receipt, encode(seal.document())),
        )

    def prefix(self, cutoff):
        with self.batch() as conn:
            selected = []
            for kind, codec in (("start", Spawn), ("end", End)):
                rows = conn.execute(
                    "SELECT payload FROM events WHERE kind=? AND receipt<? ORDER BY trace,shard,epoch,attempt",
                    (kind, cutoff),
                )
                selected.append(tuple(codec.read(json.loads(raw)) for raw, in rows))
            marks = conn.execute(
                "SELECT payload FROM progress WHERE receipt<? ORDER BY shard,epoch,serial",
                (cutoff,),
            )
            return Prefix(
                *selected, tuple(Seal.read(json.loads(raw)) for raw, in marks)
            )

    def statistics(self):
        with self.batch() as conn:
            counts = dict(
                conn.execute("SELECT kind,COUNT(*) FROM events GROUP BY kind")
            )
            counts["seals"] = conn.execute("SELECT COUNT(*) FROM progress").fetchone()[
                0
            ]
            counts["staged"] = conn.execute("SELECT COUNT(*) FROM staged").fetchone()[0]
            counts["launches"] = conn.execute(
                "SELECT COUNT(*) FROM launches"
            ).fetchone()[0]
            counts["approvals"] = conn.execute(
                "SELECT COUNT(*) FROM approvals"
            ).fetchone()[0]
            return counts

    def document(self, kind, key, value=None, conn=None):
        if kind not in ("slices", "staged"):
            raise ValueError("invalid spool document type")
        column = "key" if kind == "slices" else "name"
        if conn is None:
            with self.batch(write=value is not None) as active:
                return self.document(kind, key, value, active)
        raw = conn.execute(
            f"SELECT digest,payload FROM {kind} WHERE {column}=?", (key,)
        ).fetchone()
        if value is None:
            return read_doc(raw)
        checksum = digest(value)
        if raw is not None and read_doc(raw) != value:
            raise ValueError(f"{kind} entry {key} is frozen")
        conn.execute(
            f"INSERT OR IGNORE INTO {kind} VALUES (?,?,?)",
            (key, checksum, encode(value)),
        )
        return checksum
