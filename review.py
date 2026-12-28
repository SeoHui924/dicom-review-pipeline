"""Route DICOM files for review. Never export images or original identifiers."""

import csv
import re
from collections import Counter
from pathlib import Path

import pydicom
from pydicom.errors import InvalidDicomError


def normalize(value: object) -> str | None:
    raw = str(value).strip()
    return raw.zfill(9) if re.fullmatch(r"[0-9]{1,9}", raw) else None


def load_mapping(path: str | Path) -> dict[str, str]:
    """Read a strict two-column, one-to-one crosswalk."""
    lookup, reverse = {}, {}
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if sorted(reader.fieldnames or []) != ["AnonymizedPatientId", "PatientId"]:
            raise ValueError("Unexpected mapping columns")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("Malformed mapping row")
            key = normalize(row["PatientId"])
            alias = (row["AnonymizedPatientId"] or "").strip()
            if not key or not re.fullmatch(r"DEMO-[0-9]{3}", alias):
                raise ValueError("Invalid mapping format")
            if lookup.get(key, alias) != alias or reverse.get(alias, key) != key:
                raise ValueError("Conflicting mapping")
            lookup[key], reverse[alias] = alias, key
    if not lookup:
        raise ValueError("Empty mapping")
    return lookup


def classify(ds, lookup: dict) -> tuple[str, str, str]:
    """Return an alias, the highest priority outcome and all detected reasons."""
    key = normalize(ds.get("PatientID", ""))
    alias = lookup.get(key, "")
    reasons = []
    if not key:
        reasons.append("invalid_id")
    elif not alias:
        reasons.append("unmapped")
    description = " ".join(str(ds.get("SeriesDescription", "")).casefold().split())
    if any(term in description for term in ("exam summary", "dose report")):
        reasons.append("report")
    flag = str(ds.get("BurnedInAnnotation", "")).strip().upper()
    if flag != "NO":
        reasons.append("burned_in" if flag == "YES" else "unknown_annotation")
    if str(ds.get("Modality", "")).strip() not in {"CR", "DX", "US"}:
        reasons.append("unsupported")
    if any(x in reasons for x in ("invalid_id", "unmapped", "unsupported")):
        status = "hold"
    elif "report" in reasons or "burned_in" in reasons:
        status = "exclude"
    elif reasons:
        status = "manual_review"
    else:
        status = "standard_review"
    return alias, status, "|".join(reasons)


def scan(folder: str | Path, mapping: str | Path, destination: str | Path) -> dict:
    """Build a new CSV for one deterministic review run."""
    lookup = load_mapping(mapping)
    counts = Counter()
    paths = sorted(
        p for p in Path(folder).rglob("*") if p.is_file() and p.suffix.lower() == ".dcm"
    )
    if not paths:
        raise ValueError("No .dcm files found")
    with Path(destination).open("x", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(["case", "alias", "status", "reasons"])
        for index, path in enumerate(paths, 1):
            try:
                ds = pydicom.dcmread(
                    path,
                    stop_before_pixels=True,
                    specific_tags=[
                        "PatientID",
                        "Modality",
                        "SeriesDescription",
                        "BurnedInAnnotation",
                    ],
                )
                result = classify(ds, lookup)
            except (InvalidDicomError, OSError, EOFError, ValueError):
                result = "", "hold", "read_error"
            writer.writerow([index, *result])
            counts[result[1]] += 1
    return dict(counts)
