#!/usr/bin/env python3
"""Compare HTML exports before and after sanitization for a folder of OCF archives."""

import argparse
import logging
import os
import re
import sys
import zipfile
from collections.abc import Iterator
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import UTC, datetime
from difflib import unified_diff
from functools import cache
from io import StringIO
from itertools import islice
from pathlib import Path
from typing import TextIO
from xml.etree import ElementTree

from jats_classes import Article, JATSDocument
from jats_exporters import HtmlExporter, HtmlExporterStandalone, JatsExporter
from lxml import etree
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn
from rich.table import Column
from shared.XMLParser import create_xml_parser
from tinycss2 import parse_declaration_list, serialize
from tinyhtml5 import parse

_BLOCK_TAGS = {
    "aside",
    "blockquote",
    "body",
    "caption",
    "col",
    "colgroup",
    "dd",
    "div",
    "dl",
    "dt",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "head",
    "html",
    "li",
    "nav",
    "ol",
    "p",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "ul",
}


def normalize_html(html: str) -> str:
    """Compare HTML structure while allowing serialization and link hardening."""
    root = parse(html, namespace_html_elements=False)
    head = root.find("head")
    charset = head.find("meta[@charset]") if head is not None else None
    if head is not None and charset is not None and charset.get("charset", "").lower() == "utf-8":
        for meta in head.findall("meta"):
            # libxslt inserts an equivalent, legacy charset declaration.
            if (
                meta.get("http-equiv", "").lower() == "content-type"
                and re.sub(r"\s+", "", meta.get("content", "")).lower() == "text/html;charset=utf-8"
            ):
                head.remove(meta)

    for element in root.iter():
        for child in list(element):
            if child.tag is ElementTree.Comment:
                # Preserve the surrounding text even when the comment is removed.
                index = list(element).index(child)
                if index:
                    previous = element[index - 1]
                    previous.tail = (previous.tail or "") + (child.tail or "")
                else:
                    element.text = (element.text or "") + (child.tail or "")
                element.remove(child)

        if element.tag == "a" and set(element.get("rel", "").split()) == {"noopener", "noreferrer"}:
            del element.attrib["rel"]
        if "charset" in element.attrib:
            element.attrib["charset"] = element.attrib["charset"].lower()
        if "style" in element.attrib:
            declarations = parse_declaration_list(element.attrib["style"], skip_comments=True, skip_whitespace=True)
            if all(declaration.type == "declaration" for declaration in declarations):
                element.attrib["style"] = ";".join(
                    f"{declaration.lower_name}:{serialize(declaration.value).strip()}"
                    f"{' !important' if declaration.important else ''}"
                    for declaration in declarations
                )
        if element.tag in _BLOCK_TAGS:
            children = list(element)
            if "\n" in (element.text or "") and not element.text.strip():
                element.text = None
            for index, child in enumerate(children):
                next_tag = children[index + 1].tag if index + 1 < len(children) else None
                if (
                    "\n" in (child.tail or "")
                    and not child.tail.strip()
                    and (
                        element.tag == "head"
                        or child.tag in _BLOCK_TAGS
                        or next_tag in _BLOCK_TAGS
                        or next_tag is None
                        or child.get("class") == "named-anchor"
                    )
                ):
                    child.tail = None
        attributes = sorted(
            (name, value)
            for name, value in element.attrib.items()
            if not (isinstance(element.tag, str) and not element.tag.startswith("{") and name.startswith("xmlns:"))
        )
        element.attrib.clear()
        element.attrib.update(attributes)

    return ElementTree.tostring(root, encoding="unicode")


def write_diff(report: TextIO, label: str, original: str, cleaned: str, exact: bool) -> bool:
    if exact:
        before, after = original, cleaned
    else:
        before, after = normalize_html(original), normalize_html(cleaned)
    if before == after:
        return True

    print(f"\nDIFF {label}", file=report)
    if exact:
        before_lines = before.splitlines(keepends=True)
        after_lines = after.splitlines(keepends=True)
    else:
        before_lines = re.split(r"(?<=>)(?=<)", before)
        after_lines = re.split(r"(?<=>)(?=<)", after)
    for line in unified_diff(
        before_lines,
        after_lines,
        fromfile=f"{label} (without sanitizer)",
        tofile=f"{label} (with sanitizer)",
    ):
        print(line, end="" if line.endswith("\n") else "\n", file=report)
    return False


@dataclass
class ArchiveResult:
    path: Path
    xml_entries: int = 0
    matches: int = 0
    mismatches: int = 0
    errors: int = 0
    messages: list[str] = field(default_factory=list)
    report: str = ""


@cache
def worker_exporters():
    # Keep routine JATS parsing warnings from interrupting the progress display.
    logging.getLogger("jats_classes").setLevel(logging.ERROR)
    return (HtmlExporter(), HtmlExporterStandalone()), JatsExporter(), create_xml_parser()


def report_error(result: ArchiveResult, report: TextIO, label: str, error: Exception) -> None:
    message = f"ERROR {label}: {error}"
    result.messages.append(message)
    print(f"\n{message}", file=report)
    result.errors += 1


def compare_archive(folder: Path, path: Path, exact: bool) -> ArchiveResult:
    exporters, jats_exporter, xml_parser = worker_exporters()
    result = ArchiveResult(path)
    with StringIO() as report:
        try:
            with zipfile.ZipFile(folder / path) as archive:
                entries = sorted(
                    (
                        entry
                        for entry in archive.infolist()
                        if not entry.is_dir() and Path(entry.filename).suffix.lower() == ".xml"
                    ),
                    key=lambda entry: entry.filename,
                )
                if not entries:
                    raise ValueError("archive contains no XML files")
                result.xml_entries = len(entries)
                for entry in entries:
                    label = f"{path}::{entry.filename}"
                    try:
                        article = etree.fromstring(archive.read(entry), parser=xml_parser)
                        if article.tag != "article":
                            raise ValueError(f"expected a JATS article, found {article.tag!r}")
                        doc = JATSDocument(Article.from_xml_element(article))
                        xml = etree.fromstring(jats_exporter.export(doc))
                        for exporter in exporters:
                            # Share one transform result so generated IDs are identical.
                            transformed = exporter.transform(xml)
                            original = exporter._add_doctype(str(transformed))
                            cleaned = exporter._add_doctype(exporter._clean_result(transformed))
                            export_label = f"{label} [{Path(exporter.XSL_PATH).name}]"
                            if write_diff(report, export_label, original, cleaned, exact):
                                result.matches += 1
                            else:
                                result.messages.append(f"DIFF {export_label}")
                                result.mismatches += 1
                    except (etree.LxmlError, ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
                        report_error(result, report, label, exc)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            report_error(result, report, str(path), exc)
        result.report = report.getvalue()
    return result


def archive_results(folder: Path, archives: list[Path], exact: bool, workers: int) -> Iterator[ArchiveResult]:
    if workers == 1:
        for path in archives:
            yield compare_archive(folder, path, exact)
        return

    # Separate processes let the Python HTML parsing and diffing run in parallel.
    remaining = iter(archives)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(compare_archive, folder, path, exact) for path in islice(remaining, workers)}
        while pending:
            completed, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in completed:
                path = next(remaining, None)
                if path is not None:
                    pending.add(pool.submit(compare_archive, folder, path, exact))
                yield future.result()


def compare_archives(
    folder: Path, archives: list[Path], report: TextIO, exact: bool, progress: Progress, workers: int
) -> tuple[int, int, int, int]:
    xml_entries = matches = mismatches = errors = 0
    task = progress.add_task(f"Comparing archives with {workers} workers", total=len(archives))
    console = progress.console
    if progress.disable:
        console.print(f"Comparing {len(archives)} archives with {workers} workers")
    for completed, result in enumerate(archive_results(folder, archives, exact, workers), start=1):
        xml_entries += result.xml_entries
        matches += result.matches
        mismatches += result.mismatches
        errors += result.errors
        report.write(result.report)
        label = f"[Archive {completed}/{len(archives)}] {result.path} ({result.xml_entries} XML entries)"
        if progress.disable:
            console.print(label)
        progress.update(task, completed=completed, description=label, refresh=True)
        for message in result.messages:
            console.print(message)

    progress.update(task, description="Comparison complete", refresh=True)
    return xml_entries, matches, mismatches, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Folder to search recursively for .ocf archives")
    parser.add_argument(
        "--exact", action="store_true", help="Compare serialized HTML exactly, including formatting and injected rel"
    )
    parser.add_argument(
        "--report", type=Path, help="Path for a new report (default: a timestamped report in the input folder)"
    )
    parser.add_argument(
        "-j",
        "--workers",
        type=int,
        default=max(1, (os.process_cpu_count() or 1) - 1),
        help="Parallel archive workers (default: available logical CPUs minus one, at least one)",
    )
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least one")
    if not args.folder.is_dir():
        parser.error(f"not a directory: {args.folder}")
    archives = sorted(
        path.relative_to(args.folder) for path in args.folder.rglob("*.ocf", case_sensitive=False) if path.is_file()
    )
    if not archives:
        parser.error(f"no .ocf files found in {args.folder}")
    workers = min(args.workers, len(archives))

    report_path = args.report
    if report_path is None:
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
        report_path = args.folder / f"ocf-html-comparison-{timestamp}.txt"
    try:
        with report_path.open("x", encoding="utf-8") as report:
            print("OCF HTML comparison", file=report)
            print(f"Input: {args.folder.resolve()}", file=report)
            print(f"Archives: {len(archives)}", file=report)
            print(f"Workers: {workers}", file=report)
            print(f"Comparison: {'exact' if args.exact else 'normalized'}", file=report)
            console = Console(stderr=True, markup=False, highlight=False)
            with Progress(
                BarColumn(bar_width=24),
                TaskProgressColumn(),
                TextColumn("{task.description}", markup=False, table_column=Column(no_wrap=True)),
                console=console,
                disable=not console.is_interactive,
                auto_refresh=False,
                redirect_stdout=False,
                redirect_stderr=False,
            ) as progress:
                xml_entries, matches, mismatches, errors = compare_archives(
                    args.folder, archives, report, args.exact, progress, workers
                )
            summary = (
                "Comparison summary\n"
                f"  Archives scanned:   {len(archives):,}\n"
                f"  XML entries found:  {xml_entries:,}\n"
                f"  Exports compared:   {matches + mismatches:,}\n"
                f"  Matching exports:   {matches:,}\n"
                f"  Mismatched exports: {mismatches:,}\n"
                f"  Errors:             {errors:,}"
            )
            print(f"\n{summary}")
            print(f"\n{summary}", file=report)
    except OSError as exc:
        parser.error(f"could not write report {report_path}: {exc}")

    print(f"Report: {report_path.resolve()}")
    return 2 if errors else int(mismatches > 0)


if __name__ == "__main__":
    sys.exit(main())
