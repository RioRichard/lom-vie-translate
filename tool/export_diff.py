"""Export side-by-side proofreading diffs from translation details.

Produces UTF-8 HTML or CSV artifacts with ``Name``, ``Original``, ``Raw``,
``Translated``, glossary highlights, and validation warnings joined from an
optional ``failed_entries.json`` report.
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from src.file_processor import load_failed_entries_report
from src.glossary import find_original_matches, load_glossary
from src.utils import atomic_write_text


def _normalize_details(details: Any) -> list[dict[str, str]]:
    if isinstance(details, dict):
        raw_entries = details.get("Entries")
        if raw_entries is None:
            raw_entries = details.get("entries")
        if raw_entries is None:
            raw_entries = details.get("Details")
        details = raw_entries
    if not isinstance(details, list):
        raise ValueError("Translation details must be a list of entry objects or contain one.")

    normalized: list[dict[str, str]] = []
    for idx, item in enumerate(details):
        if not isinstance(item, dict):
            raise ValueError(f"Translation detail at position {idx} must be a JSON object.")
        raw_value = item.get("Raw")
        normalized.append(
            {
                "Name": str(item.get("Name") or ""),
                "Original": str(item.get("Original") or ""),
                "Raw": "" if raw_value is None else str(raw_value),
                "Translated": str(item.get("Translated") or ""),
            }
        )
    return normalized


def _warning_lookup(
    warnings: (Mapping[tuple[str, str], Sequence[str]] | Sequence[Mapping[str, Any]] | None),
) -> dict[tuple[str, str], list[str]]:
    lookup: dict[tuple[str, str], list[str]] = {}
    if warnings is None:
        return lookup
    if isinstance(warnings, Mapping):
        for key, raw_items in warnings.items():
            if not isinstance(key, tuple) or len(key) != 2:
                continue
            name, original = str(key[0]), str(key[1]).strip()
            items = [raw_items] if isinstance(raw_items, str) else list(raw_items or [])
            cleaned = [str(item).strip() for item in items if str(item).strip()]
            if cleaned:
                lookup.setdefault((name, original), [])
                for item in cleaned:
                    if item not in lookup[(name, original)]:
                        lookup[(name, original)].append(item)
        return lookup

    for record in warnings:
        if not isinstance(record, Mapping):
            continue
        name = str(record.get("Name") or "")
        original = str(record.get("Original") or "").strip()
        raw_warnings = record.get("ValidationWarnings") or []
        if isinstance(raw_warnings, str):
            raw_warnings = [raw_warnings]
        cleaned = [str(warning).strip() for warning in raw_warnings if str(warning).strip()]
        if not cleaned:
            continue
        lookup.setdefault((name, original), [])
        for warning in cleaned:
            if warning not in lookup[(name, original)]:
                lookup[(name, original)].append(warning)
    return lookup


def _highlight_terms(text: str, terms: Sequence[str]) -> str:
    unique_terms = sorted({term for term in terms if term}, key=len, reverse=True)
    if not text or not unique_terms:
        return html.escape(text).replace("\n", "<br>\n")
    output: list[str] = []
    index = 0
    while index < len(text):
        matched = next((term for term in unique_terms if text.startswith(term, index)), None)
        if matched:
            output.append(f'<mark class="glossary">{html.escape(matched)}</mark>')
            index += len(matched)
        else:
            char = text[index]
            output.append("<br>\n" if char == "\n" else html.escape(char))
            index += 1
    return "".join(output)


def render_diff_html(
    details: Any,
    *,
    glossary: Mapping[str, str] | None = None,
    warnings: (Mapping[tuple[str, str], Sequence[str]] | Sequence[Mapping[str, Any]] | None) = None,
    title: str = "Translation Proofreading Diff",
) -> str:
    """Render side-by-side HTML rows with glossary highlights and warnings."""
    normalized = _normalize_details(details)
    glossary_map = dict(glossary or {})
    warning_map = _warning_lookup(warnings)

    rows: list[str] = []
    for record in normalized:
        name = record["Name"]
        original = record["Original"]
        raw = record["Raw"]
        translated = record["Translated"]
        matches = find_original_matches(original, glossary_map) if glossary_map else []
        original_terms = [orig for orig, _ in matches]
        translated_terms = [trans for _, trans in matches]
        warning_items = warning_map.get((name, original.strip()), [])
        glossary_text = "<br>\n".join(
            f"{html.escape(orig)} =&gt; {html.escape(trans)}" for orig, trans in matches
        )
        warning_text = "<br>\n".join(
            f'<span class="warning">{html.escape(warning)}</span>' for warning in warning_items
        )
        rows.append(
            "<tr>"
            f'<td class="name">{html.escape(name)}</td>'
            f'<td class="original">{_highlight_terms(original, original_terms)}</td>'
            f'<td class="raw">{_highlight_terms(raw, [])}</td>'
            f'<td class="translated">{_highlight_terms(translated, translated_terms)}</td>'
            f'<td class="glossary">{glossary_text}</td>'
            f'<td class="warnings">{warning_text}</td>'
            "</tr>"
        )

    escaped_title = html.escape(title)
    body_rows = "\n".join(rows)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="vi">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{escaped_title}</title>\n"
        "<style>\n"
        "body { font-family: system-ui, sans-serif; margin: 1.5rem; }\n"
        "table { border-collapse: collapse; width: 100%; table-layout: fixed; }\n"
        "th, td { border: 1px solid #ccc; padding: 0.5rem; vertical-align: top; "
        "white-space: pre-wrap; word-break: break-word; }\n"
        "th { background: #f3f4f6; text-align: left; }\n"
        "mark.glossary { background: #fff3a3; padding: 0 0.1rem; }\n"
        ".warning { color: #991b1b; font-weight: 600; }\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"<h1>{escaped_title}</h1>\n"
        "<table>\n"
        "<thead><tr>"
        "<th>Name</th><th>Original</th><th>Raw</th><th>Translated</th>"
        "<th>Glossary</th><th>Validation Warnings</th>"
        "</tr></thead>\n"
        "<tbody>\n"
        f"{body_rows}\n"
        "</tbody>\n"
        "</table>\n"
        "</body>\n"
        "</html>\n"
    )


def render_diff_csv(
    details: Any,
    *,
    glossary: Mapping[str, str] | None = None,
    warnings: (Mapping[tuple[str, str], Sequence[str]] | Sequence[Mapping[str, Any]] | None) = None,
) -> str:
    """Render UTF-8 CSV rows with side-by-side columns and glossary/warning data."""
    normalized = _normalize_details(details)
    glossary_map = dict(glossary or {})
    warning_map = _warning_lookup(warnings)

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["Name", "Original", "Raw", "Translated", "Glossary", "ValidationWarnings"])
    for record in normalized:
        name = record["Name"]
        original = record["Original"]
        matches = find_original_matches(original, glossary_map) if glossary_map else []
        glossary_text = "; ".join(f"{orig} => {trans}" for orig, trans in matches)
        warning_items = warning_map.get((name, original.strip()), [])
        warnings_text = " | ".join(warning_items)
        writer.writerow(
            [
                name,
                original,
                record["Raw"],
                record["Translated"],
                glossary_text,
                warnings_text,
            ]
        )
    return buffer.getvalue()


def export_diff(
    details: Any,
    output_path: str | Path,
    *,
    fmt: str | None = None,
    glossary: Mapping[str, str] | None = None,
    warnings: (Mapping[tuple[str, str], Sequence[str]] | Sequence[Mapping[str, Any]] | None) = None,
    title: str = "Translation Proofreading Diff",
) -> Path:
    """Write a proofreading HTML or CSV diff atomically and return its path."""
    target = Path(output_path)
    chosen_format = (fmt or ("csv" if target.suffix.lower() == ".csv" else "html")).lower()
    if chosen_format not in ("html", "csv"):
        raise ValueError(f"Unsupported diff format '{chosen_format}' (expected 'html' or 'csv').")
    if chosen_format == "csv":
        content = render_diff_csv(details, glossary=glossary, warnings=warnings)
    else:
        content = render_diff_html(details, glossary=glossary, warnings=warnings, title=title)
    return atomic_write_text(target, content)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Export a side-by-side proofreading diff (HTML or CSV) from "
            "translation_details.json with glossary highlights and validation warnings."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "-d",
        "--details",
        default="translated_output/details/translation_details.json",
        help="Path to translation_details.json",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="translated_output/proofreading_diff.html",
        help="Output path (.html or .csv; --format overrides suffix inference)",
    )
    parser.add_argument(
        "--format",
        choices=["html", "csv"],
        default=None,
        help="Output format (defaults to .csv suffix detection, otherwise HTML)",
    )
    parser.add_argument(
        "-gf",
        "--glossary-file",
        default=None,
        help="Optional glossary JSON/TXT file used to highlight terms",
    )
    parser.add_argument(
        "-fe",
        "--failed-entries",
        default=None,
        help="Optional failed_entries.json report used to attach validation warnings",
    )
    parser.add_argument(
        "--title",
        default="Translation Proofreading Diff",
        help="HTML document title",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    details_path = Path(args.details)
    if not details_path.is_file():
        parser.error(f"Translation details file not found: {details_path}")

    try:
        details = json.loads(details_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(f"Could not read translation details '{details_path}': {exc}")

    glossary_map: dict[str, str] = {}
    if args.glossary_file:
        glossary_path = Path(args.glossary_file)
        if not glossary_path.is_file():
            parser.error(f"Glossary file not found: {glossary_path}")
        try:
            _, glossary_map = load_glossary(glossary_file_path=glossary_path)
        except (OSError, ValueError) as exc:
            parser.error(f"Could not load glossary '{glossary_path}': {exc}")

    warnings: list[dict[str, Any]] | None = None
    if args.failed_entries:
        report_path = Path(args.failed_entries)
        if not report_path.is_file():
            parser.error(f"Failed entries report not found: {report_path}")
        try:
            warnings = load_failed_entries_report(report_path)
        except (OSError, ValueError) as exc:
            parser.error(f"Invalid failed entries report '{report_path}': {exc}")

    try:
        output_path = export_diff(
            details,
            args.output,
            fmt=args.format,
            glossary=glossary_map,
            warnings=warnings,
            title=args.title,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    print(f"Proofreading diff written to {output_path}")
    return 0


def main_cli(argv: list[str] | None = None) -> None:
    main(argv)


if __name__ == "__main__":
    main_cli()
