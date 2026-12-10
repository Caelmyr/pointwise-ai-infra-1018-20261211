from ..labels.service import distribution, fetch
from ..spool.contracts import digest, encode, read_doc
from .contracts import Allocation, ApprovalReceipt, Receipt


class Allocated(ValueError):
    """One launch already owns the allocation."""


class Unapproved(ValueError):
    """The batch was never approved for this compute allocation."""


class Trainer:
    def __init__(self, spool):
        self.spool = spool

    def reserve(self, allocation):
        version = self.spool.document("slices", allocation.key, allocation.record())
        return {
            "key": allocation.key,
            "config": version,
            "capacity": (allocation.stops - allocation.starts) // allocation.unit_time,
        }

    def approve(self, request):
        """Freeze an operator decision binding one batch to one allocation.

        The approval is tied to the allocation key, the exact staged batch
        name and that batch's frozen digest. A different batch (even one with
        identical labels) can never borrow the approval, and an allocation
        keeps at most one approved batch.
        """
        with self.spool.batch(write=True) as conn:
            Allocation.read(self.spool.document("slices", request.key, conn=conn))
            package = fetch(self.spool, request.batch, conn)
            checksum = digest(package.record())
            raw = conn.execute(
                "SELECT digest,payload FROM approvals WHERE slice_key=?",
                (request.key,),
            ).fetchone()
            if raw is not None:
                previous = read_doc(raw)
                if previous["batch"] != request.batch:
                    raise Allocated(
                        "allocation already approves a different frozen batch"
                    )
                if previous["batch_digest"] != checksum:
                    raise ValueError("approved batch digest no longer matches spool")
                return previous
            content = ApprovalReceipt(request.key, request.batch, checksum).record()
            conn.execute(
                "INSERT INTO approvals VALUES (?,?,?,?)",
                (request.key, request.batch, digest(content), encode(content)),
            )
        return content

    def _approval(self, conn, key):
        raw = conn.execute(
            "SELECT digest,payload FROM approvals WHERE slice_key=?", (key,)
        ).fetchone()
        return read_doc(raw) if raw else None

    def launch(self, request):
        with self.spool.batch(write=True) as conn:
            raw = conn.execute(
                "SELECT digest,payload FROM launches WHERE slice_key=?", (request.key,)
            ).fetchone()
            if raw:
                previous = read_doc(raw)
                if (
                    request.batch == previous["batch"]
                    and request.at == previous["started"]
                ):
                    return previous
                raise Allocated("allocation already claimed by an earlier training run")
            allocation = Allocation.read(
                self.spool.document("slices", request.key, conn=conn)
            )
            granted = self._approval(conn, request.key)
            if granted is None or granted["batch"] != request.batch:
                raise Unapproved(
                    "batch is not approved for this compute allocation"
                )
            package = fetch(self.spool, request.batch, conn)
            checksum = digest(package.record())
            if granted["batch_digest"] != checksum:
                raise ValueError("approved batch digest no longer matches spool")
            if package.cohort["cutoff"] > request.at:
                raise ValueError("training cannot see future receipt cutoff")
            # Only evidence-backed examples are staged; undecided samples can
            # never enter training through this path.
            ends = allocation.propose(request.at, len(package.examples))
            content = Receipt(
                request.key,
                request.at,
                request.batch,
                checksum,
                package.examples,
                allocation.unit_time,
                ends,
                allocation.stops,
            ).record()
            conn.execute(
                "INSERT INTO launches VALUES (?,?,?,?)",
                (request.key, request.batch, digest(content), encode(content)),
            )
        return content

    def status(self, key):
        with self.spool.batch() as conn:
            policy = Allocation.read(self.spool.document("slices", key, conn=conn))
            item = conn.execute(
                "SELECT digest,payload FROM launches WHERE slice_key=?", (key,)
            ).fetchone()
            return {
                "allocation": policy.record(),
                "approval": self._approval(conn, key),
                "launch": read_doc(item) if item else None,
            }

    def describe_batch(self, name):
        batch = fetch(self.spool, name)
        return {
            "batch": batch.name,
            "cohort": batch.cohort,
            "digest": digest(batch.record()),
            "summary": distribution(batch.examples),
            "undecided": [row.record() for row in batch.undecided],
        }

    def budget(self, key, name, earliest):
        with self.spool.batch() as conn:
            slot = Allocation.read(self.spool.document("slices", key, conn=conn))
            plan = fetch(self.spool, name, conn)
            total = len(plan.examples)
            earliest = max(slot.starts, plan.cohort["cutoff"], earliest)
            latest = slot.stops - total * slot.unit_time
            return {
                "allocation": key,
                "batch": name,
                "training_ticks": total * slot.unit_time,
                "example_count": total,
                "undecided": len(plan.undecided),
                "unit_time": slot.unit_time,
                "earliest": earliest,
                "latest": latest,
                "can_fit": earliest <= latest and total >= slot.minimum,
            }

    def launched_example(self, allocation_name, trace, attempt):
        launch = self.status(allocation_name)["launch"]
        if launch is None:
            raise LookupError("allocation has no launch yet")
        matches = [
            row
            for row in launch["examples"]
            if row["key"][0] == trace and row["key"][3] == attempt
        ]
        if not matches:
            raise LookupError("example is outside the launched batch")
        return {
            "allocation": allocation_name,
            "batch": launch["batch"],
            "batch_digest": launch["batch_digest"],
            "matches": matches,
        }

    def allocations(self):
        with self.spool.batch() as conn:
            index = conn.execute(
                """SELECT s.key,s.digest,s.payload,l.batch,a.batch
                                    FROM slices s
                                    LEFT JOIN launches l ON s.key=l.slice_key
                                    LEFT JOIN approvals a ON s.key=a.slice_key
                                    ORDER BY s.key"""
            ).fetchall()
        output = []
        for row in index:
            key, checksum, payload, launched_batch, approved_batch = row
            record = Allocation.read(read_doc((checksum, payload))).record()
            state = "claimed" if launched_batch is not None else (
                "approved" if approved_batch is not None else "open"
            )
            output.append(
                {
                    **record,
                    "batch": launched_batch,
                    "approved_batch": approved_batch,
                    "state": state,
                }
            )
        return output
