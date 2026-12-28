"""Generate synthetic uncompressed DICOM images and print the review queue."""

from pathlib import Path
from tempfile import TemporaryDirectory

from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import (
    ExplicitVRLittleEndian,
    SecondaryCaptureImageStorage,
    generate_uid,
)

from review import scan


def fixtures(root):
    mapping = root / "mapping.csv"
    mapping.write_text(
        "PatientId,AnonymizedPatientId\n12,DEMO-001\n34,DEMO-002\n",
        encoding="utf-8-sig",
    )
    folder = root / "images" / "batch"
    folder.mkdir(parents=True)
    for i, (pid, flag, series) in enumerate(
        [
            ("000000012", "NO", "Chest PA"),
            ("34", None, "Chest AP"),
            ("12", "YES", "Chest PA"),
            ("34", "NO", "Dose Report"),
            ("99", "NO", "Chest PA"),
            ("A-1", "YES", "Chest PA"),
        ],
        1,
    ):
        path = folder / f"{i}.dcm"
        meta = FileMetaDataset()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds = FileDataset(str(path), {}, file_meta=meta, preamble=bytes(128))
        ds.SOPClassUID = SecondaryCaptureImageStorage
        ds.SOPInstanceUID = generate_uid()
        ds.PatientID, ds.Modality, ds.SeriesDescription = pid, "DX", series
        if flag:
            ds.BurnedInAnnotation = flag
        ds.Rows = ds.Columns = 8
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.BitsAllocated = ds.BitsStored = 8
        ds.HighBit, ds.PixelRepresentation = 7, 0
        ds.PixelData = bytes(range(64))
        ds.save_as(path, enforce_file_format=True)
    (folder / "7.dcm").write_bytes(b"broken")
    return mapping


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        root = Path(temp)
        report = root / "review.csv"
        print(scan(root / "images", fixtures(root), report))
        print(report.read_text(encoding="utf-8-sig"))
