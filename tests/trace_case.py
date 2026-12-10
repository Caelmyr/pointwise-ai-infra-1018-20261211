from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from horizonfeed.cohorts.contracts import Query
from horizonfeed.sessions.service import json_lines
from horizonfeed.spool.service import Spool
from horizonfeed.trainer.contracts import Allocation

DATA = Path(__file__).resolve().parents[1] / "sample_data"


def read(kind):
    return json.loads((DATA / (kind + ".json")).read_text())


def rows(kind="complete-prefix"):
    return list(json_lines(DATA / (kind + ".jsonl")))


class TraceCase(TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.db = Path(sandbox.name) / "label.sqlite"
        self.source = Spool(self.db)
        self.query = Query.read(read("early"))
        self.slot = Allocation.read(read("night-slot"))
        self.messages = rows()

    def payload(self, index=0, **extra):
        msg = deepcopy(self.messages[index])
        msg["item"].update(extra)
        return msg
