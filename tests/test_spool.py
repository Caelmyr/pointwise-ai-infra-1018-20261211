from horizonfeed.sessions.service import DivergentTrace
from horizonfeed.spool.service import Spool
from trace_case import TraceCase, rows


class TestSpool(TraceCase):
    def test_chunks_and_exact_replays_are_idempotent(self):
        self.source.collect(self.messages[:3])
        self.source.collect(self.messages[3:])
        self.source.collect(self.messages[::-1])
        result = self.source.statistics()
        self.assertEqual(
            result,
            {
                "start": 3,
                "end": 1,
                "seals": 3,
                "staged": 0,
                "launches": 0,
                "approvals": 0,
            },
        )

    def test_conflict_rolls_back_other_records(self):
        self.source.collect([self.payload()])
        newer = self.payload(family="vision")
        with self.assertRaises(DivergentTrace):
            self.source.collect([self.payload(1), newer])
        self.assertEqual(self.source.statistics()["start"], 1)

    def test_cutoff_has_consistent_start_end_and_seal_snapshots(self):
        self.source.collect(rows("partial-prefix") + rows("east-catchup"))
        first = self.source.prefix(112)
        later = self.source.prefix(118)
        self.assertEqual(
            (len(first.spawns), len(first.ends), len(first.seals)), (3, 1, 3)
        )
        self.assertEqual(
            (len(later.spawns), len(later.ends), len(later.seals)), (3, 2, 4)
        )

    def test_earliest_event_receipt_persists_across_reopen(self):
        self.source.collect([self.payload(receipt=200), self.payload()])
        reopened = Spool(self.db).prefix(112)
        self.assertEqual(len(reopened.spawns), 1)
        self.assertEqual(reopened.spawns[0].receipt, 101)

    def test_frozen_document_roundtrip_protects_payload(self):
        self.source.document("staged", "night", {"example_count": 3})
        reopened = Spool(self.db)
        self.assertEqual(reopened.document("staged", "night"), {"example_count": 3})
        with self.assertRaisesRegex(ValueError, "frozen"):
            reopened.document("staged", "night", {"example_count": 2})

    def test_missing_allocation_is_distinct_from_empty_document(self):
        with self.assertRaisesRegex(LookupError, "not been recorded"):
            self.source.document("slices", "missing")
        self.source.document("slices", "empty", {})
        self.assertEqual(self.source.document("slices", "empty"), {})
