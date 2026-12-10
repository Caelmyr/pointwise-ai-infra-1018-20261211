from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from ..cohorts.contracts import Query
from ..cohorts.service import changes
from ..labels.service import family_examples, fetch, inspect, stage
from ..sessions.contracts import label, select_fields, tick
from ..sessions.service import DivergentTrace
from ..trainer.contracts import Allocation, Approval, Launch
from ..trainer.service import Allocated, Trainer, Unapproved
from ..watermarks.service import SealConflict
from .contracts import ENDPOINTS, Reply, request_content


class API:
    def __init__(self, source):
        self.source = source
        self.trainer = Trainer(source)
        self.handlers = {
            "health": lambda _: {"alive": True},
            "routes": lambda _: {
                "routes": [f"{method} {path}" for method, path in ENDPOINTS]
            },
            "spool": lambda _: source.statistics(),
            "diff": self.diff,
            "allocations": lambda _: {"allocations": self.trainer.allocations()},
            "example": self.example,
            "family": self.family,
            "collect": self.collect,
            "scan": lambda body: inspect(source, Query.read(body)),
            "stage": self.stage,
            "reserve": lambda body: self.trainer.reserve(Allocation.read(body)),
            "approve": self.approve,
            "start": lambda body: self.trainer.launch(Launch.read(body)),
            "status": self.status,
            "batch": self.batch,
            "budget": self.budget,
        }

    def diff(self, body):
        select_fields(body, ("before", "after"))
        before = Query.read(body["before"])
        after = Query.read(body["after"])
        if before.cutoff > after.cutoff:
            raise ValueError("after cutoff must not precede before cutoff")
        return changes(self.source, before, after)

    def example(self, body):
        select_fields(body, ("key", "trace", "attempt"))
        return self.trainer.launched_example(
            label(body["key"], "allocation key"),
            label(body["trace"], "trace"),
            tick(body["attempt"], "attempt number", 1),
        )

    def family(self, body):
        select_fields(body, ("batch", "family"))
        data = fetch(self.source, label(body["batch"], "batch"))
        return family_examples(data, label(body["family"], "family"))

    def collect(self, body):
        if not isinstance(body, list):
            raise ValueError("collect expects a list of trace envelopes")
        return self.source.collect(body)

    def stage(self, body):
        select_fields(body, ("batch", "query"))
        return stage(
            self.source, label(body["batch"], "batch"), Query.read(body["query"])
        )

    def approve(self, body):
        select_fields(body, ("key", "batch"))
        return self.trainer.approve(
            Approval(
                label(body["key"], "allocation key"),
                label(body["batch"], "batch"),
            )
        )

    def status(self, body):
        select_fields(body, ("key",))
        return self.trainer.status(label(body["key"], "allocation key"))

    def batch(self, body):
        select_fields(body, ("batch",))
        return self.trainer.describe_batch(label(body["batch"], "batch"))

    def budget(self, body):
        select_fields(body, ("key", "batch", "earliest"))
        return self.trainer.budget(
            label(body["key"], "allocation key"),
            label(body["batch"], "batch"),
            tick(body["earliest"], "earliest start"),
        )

    def handle(self, verb, target, body=b""):
        try:
            url = urlsplit(target)
            if url.query or url.fragment or url.netloc or url.scheme:
                raise ValueError("expected a spool resource path")
            action = ENDPOINTS.get((verb, url.path))
            if action is None:
                return Reply(404, {"error": "endpoint unavailable"})
            return Reply(200, self.handlers[action](request_content(body, verb)))
        except (DivergentTrace, SealConflict, Allocated) as exc:
            return Reply(409, {"error": str(exc)})
        except Unapproved as exc:
            return Reply(403, {"error": str(exc)})
        except LookupError as exc:
            return Reply(404, {"error": str(exc)})
        except ValueError as exc:
            return Reply(400, {"error": str(exc)})


def length(headers):
    if headers.get("Transfer-Encoding") is not None:
        raise ValueError("expected fixed length transfer")
    lengths = headers.get_all("Content-Length", ())
    if not lengths:
        return 0
    (count,) = lengths if len(lengths) == 1 else ("invalid",)
    if len(count) > 7 or not count.isascii() or not count.isdecimal():
        raise ValueError("invalid content length")
    return tick(int(count), "content length", 0, 10**6)


def serving(source, address):
    api = API(source)

    class HTTP(BaseHTTPRequestHandler):
        def do_GET(self):
            self.dispatch()

        def do_POST(self):
            self.dispatch()

        def dispatch(self):
            try:
                size = length(self.headers)
                data = self.rfile.read(size)
                if len(data) != size:
                    raise ValueError("incomplete HTTP body")
            except ValueError as exc:
                reply = Reply(400, {"error": str(exc)})
            else:
                reply = api.handle(self.command, self.path, data)
            blob, headers = reply.to_http()
            self.send_response(reply.code)
            for tag, value in headers.items():
                self.send_header(tag, value)
            self.end_headers()
            self.wfile.write(blob)

    with ThreadingHTTPServer(address, HTTP) as server:
        server.serve_forever()
