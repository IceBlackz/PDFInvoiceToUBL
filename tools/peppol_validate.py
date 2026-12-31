"""Validate UBL files with the official Peppol BIS Billing 3.0 artefacts.

    python -m pip install saxonche lxml
    python tools/peppol_validate.py invoice.xml ...
    python tools/peppol_validate.py --samples

Runs the UBL 2.1 schemas, the CEN EN 16931 rules and the Peppol rules (including
the Dutch ones). The files are downloaded once (about 60 MB) to a cache folder.
Peppol publishes new rules twice a year: update the versions below, then rerun
--samples.
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path
import sys
import tempfile
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PEPPOL = "3.1.0"  # Mandatory from 2027-02-22.
CEN = "1.3.17"
SCHXSLT = "1.11.4"

PEPPOL_SCH = f"https://raw.githubusercontent.com/OpenPEPPOL/peppol-bis-invoice-3/{PEPPOL}/rules/sch/PEPPOL-EN16931-UBL.sch"
CEN_ZIP = f"https://github.com/ConnectingEurope/eInvoicing-EN16931/releases/download/validation-{CEN}/en16931-ubl-{CEN}.zip"
SCHXSLT_JAR = f"https://repo1.maven.org/maven2/name/dmaus/schxslt/schxslt2/{SCHXSLT}/schxslt2-{SCHXSLT}.jar"
UBL_ZIP = "https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.zip"
SVRL = "{http://purl.oclc.org/dsdl/svrl}"


def _download(url: str) -> bytes:
    print(f"Downloading {url}")
    with urlopen(url, timeout=120) as response:
        return response.read()


def prepare(cache: Path) -> None:
    """Fill the cache: cen.xslt, peppol.xslt and the UBL schemas."""
    from saxonche import PySaxonProcessor

    cache.mkdir(parents=True, exist_ok=True)
    if not (cache / "xsd").exists():
        with zipfile.ZipFile(io.BytesIO(_download(UBL_ZIP))) as archive:
            archive.extractall(cache, [name for name in archive.namelist() if name.startswith("xsd/")])
    if not (cache / "cen.xslt").exists():
        with zipfile.ZipFile(io.BytesIO(_download(CEN_ZIP))) as archive:
            (cache / "cen.xslt").write_bytes(archive.read("xslt/EN16931-UBL-validation.xslt"))
    if not (cache / "peppol.xslt").exists():
        with zipfile.ZipFile(io.BytesIO(_download(SCHXSLT_JAR))) as archive:
            (cache / "transpile.xsl").write_bytes(archive.read("content/transpile.xsl"))
        (cache / "peppol.sch").write_bytes(_download(PEPPOL_SCH))
        with PySaxonProcessor(license=False) as processor:
            transpile = processor.new_xslt30_processor().compile_stylesheet(stylesheet_file=str(cache / "transpile.xsl"))
            text = transpile.transform_to_string(source_file=str(cache / "peppol.sch"))
        (cache / "peppol.xslt").write_text(text, encoding="utf-8")


def validate(files: list[Path], cache: Path) -> dict[Path, list[str]]:
    from lxml import etree
    from saxonche import PySaxonProcessor

    results: dict[Path, list[str]] = {}
    schemas = {}
    with PySaxonProcessor(license=False) as processor:
        xslt = processor.new_xslt30_processor()
        rules = [xslt.compile_stylesheet(stylesheet_file=str(cache / name)) for name in ("cen.xslt", "peppol.xslt")]
        for path in files:
            found = results[path] = []
            document = etree.parse(str(path))
            kind = etree.QName(document.getroot()).localname
            if kind not in schemas:
                schemas[kind] = etree.XMLSchema(file=str(cache / "xsd" / "maindoc" / f"UBL-{kind}-2.1.xsd"))
            if not schemas[kind].validate(document):
                found += [f"fatal XSD line {error.line}: {error.message}" for error in schemas[kind].error_log]
            for rule in rules:
                report = etree.fromstring(rule.transform_to_string(source_file=str(path)).encode("utf-8"))
                for failure in report.iter(f"{SVRL}failed-assert"):
                    level = failure.get("flag") or failure.get("role") or "fatal"
                    text = " ".join("".join(failure.itertext()).split())
                    found.append(f"{level} {failure.get('id')}: {text}")
    return results


def write_samples(folder: Path) -> list[Path]:
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    from ubl_builder import build_ubl, ubl_to_string
    from ubl_samples import SAMPLES

    files = []
    for name, data in SAMPLES.items():
        files.append(folder / f"{name}.xml")
        files[-1].write_text(ubl_to_string(build_ubl(data)), encoding="utf-8")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate UBL files against the official Peppol rules.")
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--samples", action="store_true", help="Build and validate tests/ubl_samples.py")
    parser.add_argument("--cache", type=Path, default=Path(tempfile.gettempdir()) / f"peppol-{PEPPOL}-{CEN}")
    args = parser.parse_args()
    if not args.files and not args.samples:
        parser.error("give one or more XML files, or --samples")

    prepare(args.cache)
    with tempfile.TemporaryDirectory() as folder:
        files = args.files + (write_samples(Path(folder)) if args.samples else [])
        results = validate(files, args.cache)
    failed = False
    for path, found in results.items():
        invalid = any(not message.startswith("warning") for message in found)
        failed = failed or invalid
        print(f"{'INVALID' if invalid else 'valid  '} {path.name}")
        for message in found:
            print(f"    {message}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
