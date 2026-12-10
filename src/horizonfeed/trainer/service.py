from ..labels.service import distribution, fetch
from ..spool.contracts import digest, encode, read_doc
from .contracts import Allocation, Receipt


class Allocated(ValueError):
    """One launch already owns the allocation."""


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
            package = fetch(self.spool, request.batch, conn)
            if package.cohort["cutoff"] > request.at:
                raise ValueError("training cannot see future receipt cutoff")
            ends = allocation.propose(request.at, len(package.examples))
            content = Receipt(
                request.key,
                request.at,
                request.batch,
                digest(package.record()),
                package.examples,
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
                "launch": read_doc(item) if item else None,
            }

    def describe_batch(self, name):
        batch = fetch(self.spool, name)
        return {
            "batch": batch.name,
            "cohort": batch.cohort,
            "digest": digest(batch.record()),
            "summary": distribution(batch.examples),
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
                """SELECT s.key,s.digest,s.payload,l.batch
                                    FROM slices s LEFT JOIN launches l ON s.key=l.slice_key
                                    ORDER BY s.key"""
            ).fetchall()
        return [
            {
                **Allocation.read(read_doc((checksum, payload))).record(),
                "batch": batch,
                "state": "claimed" if batch is not None else "open",
            }
            for _, checksum, payload, batch in index
        ]
