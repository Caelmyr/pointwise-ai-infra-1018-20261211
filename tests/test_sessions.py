from horizonfeed.sessions.contracts import Spawn
from horizonfeed.sessions.service import (
    DivergentTrace,
    belongs,
    canonical_attempts,
    collect_codes,
    frame,
)
from trace_case import TraceCase


class TestSessions(TraceCase):
    def test_attempt_identity_includes_epoch(self):
        start = frame(self.payload())
        end = frame(self.payload(3, epoch="old"))
        self.assertFalse(belongs(start, end))
        self.assertTrue(belongs(start, frame(self.payload(3))))

    def test_attempt_identity_includes_retry_number(self):
        start = frame(self.payload())
        end = frame(self.payload(3, attempt=2))
        self.assertFalse(belongs(start, end))
        self.assertEqual(end.origin.key(), ("a", "w", "now", 2))

    def test_terminal_cannot_predate_attempt(self):
        end = frame(self.payload(3, event=99))
        self.assertFalse(belongs(frame(self.payload()), end))

    def test_first_receipt_is_recovered_in_replay(self):
        delayed = frame(self.payload(receipt=200))
        true = frame(self.payload())
        self.assertEqual(canonical_attempts([delayed, true]), (true,))
        self.assertEqual(canonical_attempts([true, delayed]), (true,))

    def test_conflicting_family_is_never_resolved_by_arrival(self):
        with self.assertRaises(DivergentTrace):
            canonical_attempts(
                [
                    frame(self.payload()),
                    frame(self.payload(family="vision", receipt=200)),
                ]
            )

    def test_outcome_codes_are_disjoint(self):
        labels = [frame(self.payload(3)), frame(self.payload(3, code="failed"))]
        self.assertEqual(collect_codes(labels), {"ok": 1, "failed": 1, "aborted": 0})

    def test_boolean_units_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "request units"):
            Spawn.read(self.payload(units=True)["item"])
