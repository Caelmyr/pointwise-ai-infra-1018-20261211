from dataclasses import dataclass
import json


@dataclass(frozen=True)
class Reply:
    code: int
    content: dict

    def to_http(self):
        data = (
            json.dumps(self.content, sort_keys=True, allow_nan=False).encode() + b"\n"
        )
        return data, {
            "Content-Type": "application/json",
            "Content-Length": str(len(data)),
        }


ENDPOINTS = {
    ("GET", "/healthz"): "health",
    ("GET", "/routes"): "routes",
    ("GET", "/spool"): "spool",
    ("POST", "/scan/diff"): "diff",
    ("GET", "/training/allocations"): "allocations",
    ("POST", "/training/example"): "example",
    ("POST", "/training/family"): "family",
    ("POST", "/collect"): "collect",
    ("POST", "/scan"): "scan",
    ("POST", "/training/stage"): "stage",
    ("POST", "/training/reserve"): "reserve",
    ("POST", "/training/approve"): "approve",
    ("POST", "/training/start"): "start",
    ("POST", "/training/status"): "status",
    ("POST", "/training/budget"): "budget",
    ("POST", "/training/batch"): "batch",
}


def request_content(body, method):
    if method == "GET":
        if body:
            raise ValueError("GET does not accept content")
        return None
    if len(body) > 10**6:
        raise ValueError("spool ingress accepts up to one megabyte")
    if not body:
        raise ValueError("POST requires JSON content")
    return json.loads(body)
