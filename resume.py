"""Resume a synthetic review using a local append-only checkpoint."""

import csv
import hashlib
import json
import logging
from collections import Counter
from pathlib import Path

import pydicom
from pydicom.errors import InvalidDicomError

from review import classify, load_mapping

LOG = logging.getLogger(__name__)


def batches(root: Path):
    """Visit files in deterministic directory order without a global path list."""
    for path in sorted(root.iterdir()):
        if path.is_symlink():
            continue
        if path.is_dir():
            yield from batches(path)
        elif path.suffix.lower() == ".dcm":
            yield path


def resume(root: Path, mapping: Path, state: Path, report: Path) -> dict:
    """Reuse unchanged reviews and retry unreadable files. Each report must be new."""
    lookup = load_mapping(mapping)
    policy = hashlib.sha256(
        mapping.read_bytes() + Path(__file__).with_name("review.py").read_bytes()
    ).hexdigest()
    cache = {}
    if state.exists():
        with state.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    key, result = json.loads(line)
                    if result[2] == "read_error":
                        cache.pop(key, None)
                    else:
                        cache[key] = result
                except (ValueError, TypeError, IndexError):
                    LOG.warning("Skipped damaged checkpoint record")
    counts = Counter()
    with (
        report.open("x", encoding="utf-8-sig", newline="") as out,
        state.open("a", encoding="utf-8") as log,
    ):
        if state.stat().st_size and not state_terminated(state):
            log.write("\n")
        writer = csv.writer(out)
        writer.writerow(["case", "alias", "status", "reasons"])
        for n, path in enumerate(batches(root), 1):
            key = None
            try:
                st = path.stat()
                key = hashlib.sha256(
                    repr(
                        (policy, str(path.resolve()), st.st_size, st.st_mtime_ns)
                    ).encode()
                ).hexdigest()
                if key in cache:
                    result = cache[key]
                    counts["reused"] += 1
                else:
                    result = classify(
                        pydicom.dcmread(path, stop_before_pixels=True), lookup
                    )
            except (OSError, InvalidDicomError, EOFError, ValueError):
                result = ("", "hold", "read_error")
                LOG.warning("Read error at case %d", n)
            if key and key not in cache:
                log.write(json.dumps([key, result]) + "\n")
                log.flush()
            writer.writerow([n, *result])
            counts[result[1]] += 1
            if n % 500 == 0:
                LOG.info("Reviewed %d cases", n)
    return dict(counts)


def state_terminated(path: Path) -> bool:
    """Avoid joining a truncated record and the first new record."""
    with path.open("rb") as f:
        f.seek(-1, 2)
        return f.read() == b"\n"


if __name__ == "__main__":
    from tempfile import TemporaryDirectory

    from demo import fixtures

    logging.basicConfig(level=logging.INFO)
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        args = (base / "images", fixtures(base), base / "checkpoint.jsonl")
        print(resume(*args, base / "first.csv"))
        print(resume(*args, base / "second.csv"))
