"""Tests for developer guardrail checks in ``tool/dev_checks.py``."""

from __future__ import annotations

from pathlib import Path

import pytest

from tool import dev_checks


def test_validate_commit_message_accepts_conventional_commits() -> None:
    valid_messages = [
        "feat(validation): add soft validators for CJK leakage",
        "fix(unity): reject trailing bytes in LeanLanguageCSV parser",
        "docs(v2): add refactor readiness plan",
        "refactor(pipeline): simplify retry budget accounting",
        "chore: update pre-commit hooks",
        "perf: use Aho-Corasick glossary matching",
        "style: format validation module",
        "build: add mypy to dev dependency group",
        "test: cover commit message validation",
        "feat: add dry-run preview\n\nExplain why the change matters.\nVerified: ruff + pytest.",
        'Revert "feat: add dry-run preview"',
        "Merge branch 'refactor/v2-next'",
    ]
    for message in valid_messages:
        assert dev_checks.validate_commit_message(message) == [], message


@pytest.mark.parametrize(
    "message",
    [
        "",
        "   \n# only comments\n",
        "Update files",
        "wip: half-finished work",
        "feat add missing colon",
        "feat: Capitalized summary",
        "feat: fix trailing period.",
        "feat(tooling): " + "a" * 70,
        "feat(Invalid Scope): add something",
    ],
)
def test_validate_commit_message_rejects_invalid_subjects(message: str) -> None:
    assert dev_checks.validate_commit_message(message)


def test_check_staged_paths_blocks_secrets_and_artifacts() -> None:
    blocked = [
        ".env",
        "config.toml",
        "nested/.env",
        ".venv/bin/python",
        "src/__pycache__/main.cpython-312.pyc",
        "logs/translation.log",
        "Resource/LeanLocalJson/a.json",
        "testcase/a.json",
        "translated_output/json/a.json",
        "improved_output/a.json",
        "translated_output_json/a.json",
        "patch_output/Mortal_Data/level0",
        "old_code/legacy.py",
        "game.assets.bak",
        "script.pyc",
    ]
    errors = dev_checks.check_staged_paths(blocked)
    assert len(errors) == len(blocked)

    allowed = [
        ".env.template",
        "config.toml.template",
        "src/main.py",
        "tool/dev_checks.py",
        "tests/test_dev_checks.py",
        "docs/v2-refactor-plan.md",
        "research/address-and-names-cn-en-jp-to-vn.md",
        ".github/workflows/ci.yml",
        ".pre-commit-config.yaml",
    ]
    assert dev_checks.check_staged_paths(allowed) == []


def test_check_doc_links_repo_is_clean() -> None:
    assert dev_checks.check_doc_links(Path(".")) == []


def test_check_doc_links_detects_broken_relative_link(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        "[valid](docs/guide.md) [external](https://example.com) [anchor](#section)",
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text(
        "[broken](./missing.md)\n"
        "```markdown\n[ignored-in-code-block](./missing-too.md)\n```\n"
        "`[ignored-inline](./missing-inline.md)`\n",
        encoding="utf-8",
    )
    (tmp_path / "research").mkdir()
    (tmp_path / "research" / "report.md").write_text("[guide](../docs/guide.md)", encoding="utf-8")

    broken = dev_checks.check_doc_links(tmp_path)
    assert len(broken) == 1
    assert broken[0][0].name == "guide.md"
    assert broken[0][1] == "./missing.md"


def test_dev_checks_cli_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    good_msg = tmp_path / "good.txt"
    good_msg.write_text("docs(v2): prepare refactor readiness\n", encoding="utf-8")
    assert dev_checks.main(["commit-msg", str(good_msg)]) == 0

    bad_msg = tmp_path / "bad.txt"
    bad_msg.write_text("WIP: not ready\n", encoding="utf-8")
    assert dev_checks.main(["commit-msg", str(bad_msg)]) == 1
    assert "Invalid commit message" in capsys.readouterr().err

    monkeypatch.setattr(dev_checks, "get_staged_files", lambda: ["src/main.py"])
    assert dev_checks.main(["hygiene"]) == 0
    monkeypatch.setattr(dev_checks, "get_staged_files", lambda: [".env", "tests/x.py"])
    assert dev_checks.main(["hygiene"]) == 1
    assert "Staged file hygiene violations" in capsys.readouterr().err

    (tmp_path / "README.md").write_text("[missing](docs/missing.md)", encoding="utf-8")
    assert dev_checks.main(["doc-links", "--root", str(tmp_path)]) == 1
    assert "BROKEN LINK" in capsys.readouterr().err
