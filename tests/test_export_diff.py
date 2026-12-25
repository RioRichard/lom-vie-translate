import json
from pathlib import Path

import pytest

from tool.export_diff import build_parser, export_diff, main


def _write_diff_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    details_path = tmp_path / "translation_details.json"
    details_path.write_text(
        json.dumps(
            [
                {
                    "Name": "Story/S1_L1",
                    "Original": "师兄请留步",
                    "Raw": "Sư huynh xin ở lại",
                    "Translated": "Sư huynh xin dừng bước",
                },
                {
                    "Name": "UI/Confirm",
                    "Original": "确认",
                    "Raw": None,
                    "Translated": "Xác nhận",
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    glossary_path = tmp_path / "glossary.json"
    glossary_path.write_text(
        json.dumps(
            [{"Name": "Character/1", "Original": "师兄", "Translated": "Sư huynh"}],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    failed_path = tmp_path / "failed_entries.json"
    failed_path.write_text(
        json.dumps(
            {
                "Mode": "translate",
                "FailedCount": 1,
                "Entries": [
                    {
                        "File": "sample.json",
                        "Index": 0,
                        "Name": "Story/S1_L1",
                        "Original": "师兄请留步",
                        "Mode": "translate",
                        "Task": "translate_story",
                        "Route": "local.t.m",
                        "Error": "soft warning only",
                        "ValidationOutcome": "soft_accepted",
                        "ValidationRetries": 0,
                        "ValidationWarnings": ["Length ratio outside range"],
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return details_path, glossary_path, failed_path


def test_export_diff_html_and_csv_include_side_by_side_glossary_and_warnings(
    tmp_path: Path,
) -> None:
    details_path, glossary_path, failed_path = _write_diff_inputs(tmp_path)
    html_path = tmp_path / "proofreading" / "diff.html"
    csv_path = tmp_path / "proofreading" / "diff.csv"

    assert (
        main(
            [
                "-d",
                str(details_path),
                "-o",
                str(html_path),
                "-gf",
                str(glossary_path),
                "-fe",
                str(failed_path),
                "--title",
                "Kiểm tra <UX>",
            ]
        )
        == 0
    )
    html_content = html_path.read_text(encoding="utf-8")
    assert '<meta charset="utf-8">' in html_content
    assert "<title>Kiểm tra &lt;UX&gt;</title>" in html_content
    assert "<h1>Kiểm tra &lt;UX&gt;</h1>" in html_content
    assert (
        "<th>Name</th><th>Original</th><th>Raw</th><th>Translated</th>"
        "<th>Glossary</th><th>Validation Warnings</th>"
    ) in html_content
    assert '<mark class="glossary">师兄</mark>请留步' in html_content
    assert '<mark class="glossary">Sư huynh</mark> xin dừng bước' in html_content
    assert "Sư huynh xin ở lại" in html_content
    assert '<span class="warning">Length ratio outside range</span>' in html_content
    assert "师兄 =&gt; Sư huynh" in html_content
    assert "\\u" not in html_content
    assert [p for p in html_path.parent.iterdir() if p.name.endswith(".tmp")] == []

    # CSV format is inferred from the .csv output suffix.
    assert (
        main(
            [
                "--details",
                str(details_path),
                "--output",
                str(csv_path),
                "--glossary-file",
                str(glossary_path),
                "--failed-entries",
                str(failed_path),
            ]
        )
        == 0
    )
    csv_content = csv_path.read_text(encoding="utf-8")
    lines = csv_content.splitlines()
    assert lines[0] == "Name,Original,Raw,Translated,Glossary,ValidationWarnings"
    assert (
        lines[1] == "Story/S1_L1,师兄请留步,Sư huynh xin ở lại,Sư huynh xin dừng bước,"
        "师兄 => Sư huynh,Length ratio outside range"
    )
    assert lines[2] == "UI/Confirm,确认,,Xác nhận,,"
    assert "\\u" not in csv_content
    assert "Sư huynh" in csv_content


def test_export_diff_wrapper_validation_and_cli_errors(tmp_path: Path) -> None:
    parser = build_parser()
    args = parser.parse_args(["--details", "details.json", "--output", "out.csv"])
    assert args.details == "details.json"
    assert args.output == "out.csv"

    details_wrapper = {
        "Entries": [
            {
                "Name": "UI/Confirm",
                "Original": "确认",
                "Raw": None,
                "Translated": "Xác nhận",
            }
        ]
    }
    with pytest.raises(ValueError, match="Unsupported diff format"):
        export_diff(details_wrapper, tmp_path / "diff.html", fmt="pdf")
    with pytest.raises(ValueError, match="Translation details must be a list"):
        export_diff({"unexpected": []}, tmp_path / "diff.html")

    details_path, _, _ = _write_diff_inputs(tmp_path)
    with pytest.raises(SystemExit):
        main(["--details", str(tmp_path / "missing.json"), "--output", str(tmp_path / "x.html")])
    with pytest.raises(SystemExit):
        main(
            [
                "--details",
                str(details_path),
                "--output",
                str(tmp_path / "x.html"),
                "--glossary-file",
                str(tmp_path / "missing_glossary.json"),
            ]
        )
    with pytest.raises(SystemExit):
        main(
            [
                "--details",
                str(details_path),
                "--output",
                str(tmp_path / "x.html"),
                "--failed-entries",
                str(tmp_path / "missing_failed.json"),
            ]
        )
