"""Route DICOM files for review. Never export images or original identifiers."""
import csv
import re
from collections import Counter
from pathlib import Path

import pydicom
from pydicom.errors import InvalidDicomError


def normalize(value):
    raw = str(value).strip()
    return raw.zfill(9) if re.fullmatch(r"[0-9]{1,9}", raw) else None


def load_mapping(path):
    lookup, reverse = {}, {}
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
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


def classify(ds, lookup):
    key = normalize(ds.get("PatientID", ""))
    alias = lookup.get(key, "")
    reasons = []
    if not key:
        reasons.append("invalid_id")
    elif not alias:
        reasons.append("unmapped")
    description = str(ds.get("SeriesDescription", "")).lower()
    if any(term in description for term in ("exam summary", "dose report")):
        reasons.append("report")
    flag = str(ds.get("BurnedInAnnotation", "")).strip().upper()
    if flag != "NO":
        reasons.append("burned_in" if flag == "YES" else "unknown_annotation")
    if ds.get("Modality") not in {"CR", "DX", "US"}:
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


def scan(folder, mapping, destination):
    lookup = load_mapping(mapping)
    counts = Counter()
    paths = sorted(p for p in Path(folder).rglob("*") if p.is_file()
                   and p.suffix.lower() == ".dcm")
    if not paths:
        raise ValueError("No .dcm files found")
    with Path(destination).open("x", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(["case", "alias", "status", "reasons"])
        for index, path in enumerate(paths, 1):
            try:
                ds = pydicom.dcmread(path, stop_before_pixels=True,
                                     specific_tags=["PatientID", "Modality",
                                                    "SeriesDescription", "BurnedInAnnotation"])
                result = classify(ds, lookup)
            except (InvalidDicomError, OSError, EOFError, ValueError):
                result = "", "hold", "read_error"
            writer.writerow([index, *result])
            counts[result[1]] += 1
    return dict(counts)
