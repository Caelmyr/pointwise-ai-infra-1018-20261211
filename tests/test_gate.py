from email.message import Message
import json
from horizonfeed.gate.service import API, length
from trace_case import TraceCase


class TestGate(TraceCase):
    def setUp(self):
        super().setUp()
        self.api = API(self.source)

    def post(self, key, payload):
        return self.api.handle("POST", key, json.dumps(payload).encode())

    def test_health_route_and_inventory(self):
        self.assertEqual(self.api.handle("GET", "/healthz").content, {"alive": True})
        routes = self.api.handle("GET", "/routes").content["routes"]
        self.assertIn("POST /training/start", routes)
        self.assertIn("POST /scan", routes)

    def test_unexpected_keys_in_launch_are_rejected(self):
        result = self.post(
            "/training/start", {"key": "early", "batch": "training", "wrong": 112}
        )
        self.assertEqual(result.code, 400)
        self.assertIn("unexpected fields", result.content["error"])

    def test_flow_uses_persisted_batch_at_start(self):
        self.post("/collect", self.messages)
        self.post("/training/reserve", self.slot.record())
        prepared = self.post(
            "/training/stage", {"batch": "full", "query": self.query.record()}
        )
        grant = self.post(
            "/training/approve",
            {"key": self.slot.key, "batch": "full"},
        )
        result = self.post(
            "/training/start", {"key": self.slot.key, "batch": "full", "at": 112}
        )
        self.assertEqual(prepared.code, 200)
        self.assertEqual(grant.code, 200)
        self.assertEqual(result.code, 200)
        self.assertEqual(result.content["batch_digest"], prepared.content["digest"])

    def test_unapproved_start_is_rejected_and_keeps_section_open(self):
        self.post("/collect", self.messages)
        self.post("/training/reserve", self.slot.record())
        self.post(
            "/training/stage", {"batch": "full", "query": self.query.record()}
        )
        result = self.post(
            "/training/start", {"key": self.slot.key, "batch": "full", "at": 112}
        )
        self.assertEqual(result.code, 403)
        status = self.post("/training/status", {"key": self.slot.key})
        self.assertIsNone(status.content["launch"])

    def test_overlapping_requests_get_explicit_conflict(self):
        self.post("/collect", [self.payload()])
        result = self.post("/collect", [self.payload(family="other")])
        self.assertEqual(result.code, 409)
        self.assertIn("divergent event", result.content["error"])

    def test_multiple_lengths_are_rejected(self):
        headers = Message()
        headers["Content-Length"] = "1"
        headers["Content-Length"] = "1"
        with self.assertRaisesRegex(ValueError, "content length"):
            length(headers)

    def test_scan_refuses_nonlocal_targets(self):
        result = self.post("https://other.test/scan", self.query.record())
        self.assertEqual(result.code, 400)
