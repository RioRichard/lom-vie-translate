"""Developer guardrails shared by pre-commit hooks and CI.

Subcommands:
- ``commit-msg <file>``: validate a Conventional Commit message.
- ``hygiene``: reject staged secrets and local/generated artifacts.
- ``doc-links``: verify relative links in README, AGENTS, docs/, and research/.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

CONVENTIONAL_COMMIT_RE = re.compile(
    r"^(?P<type>feat|fix|docs|refactor|test|chore|perf|style|build)"
    r"(?:\((?P<scope>[a-z0-9][a-z0-9/-]*)\))?: (?P<summary>\S.*)$"
)
ALLOWED_SUBJECT_PREFIXES = ("Merge ", 'Revert "')
FORBIDDEN_EXACT_NAMES = {".env", "config.toml"}
FORBIDDEN_DIR_PARTS = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}
FORBIDDEN_PREFIXES = (
    "logs/",
    "Resource/",
    "testcase/",
    "translated_output/",
    "improved_output/",
    "translated_output_json/",
    "patch_output/",
    "old_code/",
)
FORBIDDEN_SUFFIXES = (".bak", ".pyc", ".pyo")
MAX_SUBJECT_LENGTH = 72


def validate_commit_message(message: str) -> list[str]:
    """Return Conventional Commit validation errors for a commit message."""
    subject = ""
    for raw_line in message.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        subject = line
        break

    if not subject:
        return ["commit message is empty"]
    if subject.startswith(ALLOWED_SUBJECT_PREFIXES):
        return []

    errors: list[str] = []
    match = CONVENTIONAL_COMMIT_RE.match(subject)
    if not match:
        errors.append(
            "subject must match '<type>(<optional-scope>): <lowercase imperative summary>' "
            "using an allowed type (feat, fix, docs, refactor, test, chore, perf, style, build)"
        )
    if len(subject) > MAX_SUBJECT_LENGTH:
        errors.append(f"subject must be <= {MAX_SUBJECT_LENGTH} characters (got {len(subject)})")
    if subject.endswith("."):
        errors.append("subject must not end with a period")
    if match and not match.group("summary")[0].islower():
        errors.append("summary after ': ' must start with a lowercase character")
    return errors


def check_staged_paths(paths: list[str]) -> list[str]:
    """Return hygiene violations for staged repository-relative paths."""
    errors: list[str] = []
    for raw_path in paths:
        path = raw_path.strip().replace("\\", "/")
        if not path:
            continue
        parts = path.split("/")
        name = parts[-1]
        if name in FORBIDDEN_EXACT_NAMES:
            errors.append(f"forbidden secret/config file staged: {path}")
            continue
        if any(part in FORBIDDEN_DIR_PARTS for part in parts):
            errors.append(f"forbidden cache/virtualenv path staged: {path}")
            continue
        if path.startswith(FORBIDDEN_PREFIXES):
            errors.append(f"forbidden local/generated artifact staged: {path}")
            continue
        if path.endswith(FORBIDDEN_SUFFIXES):
            errors.append(f"forbidden backup/bytecode file staged: {path}")
            continue
    return errors


def get_staged_files() -> list[str]:
    """Return staged added/copied/modified/renamed paths from Git."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _markdown_files(root: Path) -> list[Path]:
    files: list[Path] = [root / "README.md", root / "AGENTS.md"]
    for folder in ("docs", "research"):
        directory = root / folder
        if directory.is_dir():
            files.extend(sorted(directory.rglob("*.md")))
    return [path for path in files if path.is_file()]


def check_doc_links(root: Path | None = None) -> list[tuple[Path, str]]:
    """Return broken relative markdown links found under ``root``."""
    base = (root or Path.cwd()).resolve()
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    broken: list[tuple[Path, str]] = []
    for md in _markdown_files(base):
        text = md.read_text(encoding="utf-8")
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        text = re.sub(r"`[^`]+`", "", text)
        for raw in link_re.findall(text):
            if raw.startswith(("http://", "https://", "mailto:", "#")):
                continue
            rel = raw.split("#", 1)[0].strip()
            if not rel:
                continue
            if not (md.parent / rel).resolve().exists():
                broken.append((md, raw))
    return broken


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    commit_parser = subparsers.add_parser("commit-msg", help="Validate a commit message file")
    commit_parser.add_argument("message_file", help="Path to commit message file")

    subparsers.add_parser("hygiene", help="Check staged files for secrets/artifacts")
    links_parser = subparsers.add_parser("doc-links", help="Check relative markdown links")
    links_parser.add_argument("--root", default=".", help="Repository root (default: cwd)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "commit-msg":
        message = Path(args.message_file).read_text(encoding="utf-8")
        errors = validate_commit_message(message)
        if errors:
            print("Invalid commit message:", file=sys.stderr)
            for error in errors:
                print(f"  - {error}", file=sys.stderr)
            print(
                f"\nSubject: {message.strip().splitlines()[0] if message.strip() else ''}",
                file=sys.stderr,
            )
            return 1
        return 0

    if args.command == "hygiene":
        try:
            staged = get_staged_files()
        except subprocess.CalledProcessError as exc:
            print(f"Failed to inspect staged files: {exc}", file=sys.stderr)
            return 1
        errors = check_staged_paths(staged)
        if errors:
            print("Staged file hygiene violations:", file=sys.stderr)
            for error in errors:
                print(f"  - {error}", file=sys.stderr)
            return 1
        return 0

    if args.command == "doc-links":
        root = Path(args.root)
        broken = check_doc_links(root)
        if broken:
            for md, raw in broken:
                print(f"BROKEN LINK in {md}: {raw}", file=sys.stderr)
            return 1
        print(
            f"All relative markdown links valid across {len(_markdown_files(root.resolve()))} files."
        )
        return 0

    return 2


def main_cli(argv: list[str] | None = None) -> None:
    raise SystemExit(main(argv))


if __name__ == "__main__":
    main_cli()
