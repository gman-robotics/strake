"""GMA-764 deviations registry: schema, README rules, and zero-PII guard.

Checks docs/deviations/ against the registry rules (modeled on re-crm-poc,
stdlib unittest port for strake). Negative cases use temp dirs. No network.
"""

from __future__ import annotations

import re
import tempfile
import unittest
from datetime import date
from pathlib import Path


def _repo_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "docs" / "deviations").is_dir():
        return cwd
    return Path(__file__).resolve().parents[2]


ROOT = _repo_root()
DEVIATIONS_DIR = ROOT / "docs" / "deviations"
NAME_RE = re.compile(r"^[0-9]{3}-[a-z0-9]+(-[a-z0-9]+)*\.md$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REQUIRED_HEADINGS = ("## Intentional behavior", "## Why", "## Do not revert", "## Revisit when")
MAX_LINES = 50

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
ALLOWED_EMAIL_DOMAINS = frozenset({"example.test", "example.com"})
PHONE_RE = re.compile(r"\b(?:\+1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b")
UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
SECRET_TOKEN_RE = re.compile(r"\b(?:sk|ghp|gho|xoxb|xoxp)-[A-Za-z0-9_-]{8,}\b")
DATABASE_URL_RE = re.compile(r"(?:postgres(?:ql)?|mysql|mongodb)://", re.IGNORECASE)
# A capitalized street-name word must precede a full-word suffix; short
# abbreviations like "st" or "way" false-positive on ordinary prose.
STREET_ADDRESS_RE = re.compile(
    r"\b\d+\s+(?:[NSEW]\.?\s+)?"
    r"(?:[A-Z][a-z]+\s+){1,3}"
    r"(?i:street|avenue|road|drive|lane|court|circle|boulevard|terrace|trail|parkway|highway)\b\.?"
)


def deviation_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.iterdir() if p.is_file() and p.name != "README.md")


def registry_errors(directory: Path) -> list[str]:
    """README rules, file naming/title, and required fields."""
    errors: list[str] = []
    readme = directory / "README.md"
    if not readme.is_file():
        return ["README.md is missing"]
    rules = readme.read_text(encoding="utf-8")
    for needle, rule in (
        ("<NNN>-<slug>.md", "naming rule placeholder"),
        ("^[0-9]{3}-[a-z0-9]+(-[a-z0-9]+)*\\.md$", "naming regex"),
        ("docs/deviations/[0-9]*.md", "no-shared-index discovery rule"),
        ("Zero-PII", "zero-PII rule"),
        ("scripts/tests/test_deviations_registry.py", "test reference"),
    ):
        if needle not in rules:
            errors.append(f"README.md: missing {rule} ({needle!r})")
    for path in deviation_files(directory):
        if NAME_RE.match(path.name) and path.name in rules:
            errors.append(f"README.md: lists deviation filename {path.name} (no shared index)")

    seen: dict[str, str] = {}
    for path in deviation_files(directory):
        rel = path.name
        if not NAME_RE.match(rel):
            errors.append(f"{rel}: filename does not match the naming regex")
            continue
        nnn = rel[:3]
        if nnn in seen:
            errors.append(f"{rel}: duplicate prefix {nnn} (also {seen[nnn]})")
        seen[nnn] = rel
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if len(lines) >= MAX_LINES:
            errors.append(f"{rel}: {len(lines)} lines; keep each file under {MAX_LINES}")
        title_prefix = f"# DEV-{nnn}: "
        if not lines or not lines[0].startswith(title_prefix) or not lines[0].removeprefix(title_prefix).strip():
            errors.append(f"{rel}: first line must be a '# DEV-{nnn}: <title>' heading")
        metadata: dict[str, str] = {}
        for line in lines:
            key, sep, value = line.partition(":")
            if sep and key in {"Status", "Owner", "Date", "Scope"}:
                metadata[key] = value.strip()
        if metadata.get("Status") not in {"active", "retired"}:
            errors.append(f"{rel}: Status: must be active or retired")
        if metadata.get("Owner") not in {"tom", "morgan"}:
            errors.append(f"{rel}: Owner: must be tom or morgan")
        raw_date = metadata.get("Date", "")
        date_ok = bool(DATE_RE.match(raw_date))
        if date_ok:
            try:
                date.fromisoformat(raw_date)
            except ValueError:
                date_ok = False
        if not date_ok:
            errors.append(f"{rel}: Date: must be a real YYYY-MM-DD date")
        if not metadata.get("Scope"):
            errors.append(f"{rel}: Scope: must be non-empty")
        for heading in REQUIRED_HEADINGS:
            if heading not in lines:
                errors.append(f"{rel}: missing heading {heading!r}")
    return errors


def pii_errors(text: str, rel: str) -> list[str]:
    """Zero-PII guard: only example.test/example.com emails are allowed."""
    kinds: set[str] = set()
    for line in text.splitlines():
        for match in EMAIL_RE.finditer(line):
            domain = match.group(0).rsplit("@", 1)[1].lower()
            if domain not in ALLOWED_EMAIL_DOMAINS:
                kinds.add("non-example email")
        if PHONE_RE.search(line):
            kinds.add("phone number")
        if UUID_RE.search(line):
            kinds.add("UUID id")
        if SECRET_TOKEN_RE.search(line):
            kinds.add("secret token")
        if DATABASE_URL_RE.search(line):
            kinds.add("database URL")
        if STREET_ADDRESS_RE.search(line):
            kinds.add("street address")
    return [f"{rel}: {kind}" for kind in sorted(kinds)]


def scope_errors(text: str, rel: str, repo_root: Path) -> list[str]:
    """Every repo-relative path token cited in Scope: must exist."""
    errors: list[str] = []
    for line in text.splitlines():
        if not line.startswith("Scope:"):
            continue
        for raw in line.removeprefix("Scope:").split(","):
            token = raw.strip().strip("`").rstrip(".,;")
            if not token or " " in token or "/" not in token or token.startswith("~"):
                continue  # prose or a live-home path; only repo paths are checked
            if not (repo_root / token).exists():
                errors.append(f"{rel}: Scope path does not exist in the repo: {token}")
    return errors


GOOD_FILE = """# DEV-001: Synthetic example divergence

Status: active
Owner: morgan
Date: 2026-12-23
Scope: scripts/check_pr_body.py

## Intentional behavior

The example behavior stays as written; mail uses client@example.test only.

## Why

Synthetic fixture for the registry tests.

## Do not revert

Leave the synthetic behavior alone.

## Revisit when

The fixture is no longer needed.
"""


class CommittedRegistryTests(unittest.TestCase):
    def test_registry_structure(self) -> None:
        self.assertTrue(DEVIATIONS_DIR.is_dir(), "docs/deviations/ must exist")
        errors = registry_errors(DEVIATIONS_DIR)
        self.assertEqual(errors, [], "\n".join(errors))

    def test_seed_deviations_present(self) -> None:
        prefixes = {p.name[:3] for p in deviation_files(DEVIATIONS_DIR)}
        # Subset check so later deviations never need to edit this test.
        self.assertTrue({"001", "002"} <= prefixes)

    def test_registry_zero_pii(self) -> None:
        errors: list[str] = []
        for path in sorted(DEVIATIONS_DIR.iterdir()):
            if path.is_file() and path.suffix == ".md":
                errors.extend(pii_errors(path.read_text(encoding="utf-8"), path.name))
        self.assertEqual(errors, [], "\n".join(errors))

    def test_scope_paths_exist(self) -> None:
        errors: list[str] = []
        for path in deviation_files(DEVIATIONS_DIR):
            errors.extend(scope_errors(path.read_text(encoding="utf-8"), path.name, ROOT))
        self.assertEqual(errors, [], "\n".join(errors))

    def test_readme_lists_no_deviation_filenames(self) -> None:
        readme = (DEVIATIONS_DIR / "README.md").read_text(encoding="utf-8")
        for path in deviation_files(DEVIATIONS_DIR):
            self.assertNotIn(path.name, readme)


class FixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name) / "deviations"
        self.directory.mkdir()
        (self.directory / "README.md").write_text(
            (DEVIATIONS_DIR / "README.md").read_text(encoding="utf-8"), encoding="utf-8"
        )
        (self.directory / "001-synthetic-example.md").write_text(GOOD_FILE, encoding="utf-8")

    def write_deviation(self, text: str) -> None:
        (self.directory / "001-synthetic-example.md").write_text(text, encoding="utf-8")

    def test_good_fixture_passes(self) -> None:
        self.assertEqual(registry_errors(self.directory), [])
        self.assertEqual(pii_errors(GOOD_FILE, "001-synthetic-example.md"), [])
        self.assertEqual(scope_errors(GOOD_FILE, "001-synthetic-example.md", ROOT), [])

    def test_missing_readme_fails(self) -> None:
        (self.directory / "README.md").unlink()
        errors = registry_errors(self.directory)
        self.assertTrue(any("README.md is missing" in e for e in errors))

    def test_readme_listing_deviation_filename_fails(self) -> None:
        readme = self.directory / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8") + "\n- 001-synthetic-example.md\n", encoding="utf-8"
        )
        errors = registry_errors(self.directory)
        self.assertTrue(any("lists deviation filename" in e for e in errors))

    def test_bad_filename_fails(self) -> None:
        (self.directory / "001-synthetic-example.md").rename(self.directory / "Bad_Name.md")
        errors = registry_errors(self.directory)
        self.assertTrue(any("Bad_Name.md" in e and "naming regex" in e for e in errors))

    def test_duplicate_prefix_fails(self) -> None:
        (self.directory / "001-second-file.md").write_text(GOOD_FILE, encoding="utf-8")
        errors = registry_errors(self.directory)
        self.assertTrue(any("duplicate prefix 001" in e for e in errors))

    def test_title_prefix_mismatch_fails(self) -> None:
        self.write_deviation(GOOD_FILE.replace("# DEV-001:", "# DEV-002:"))
        errors = registry_errors(self.directory)
        self.assertTrue(any("DEV-001" in e for e in errors))

    def test_missing_heading_fails(self) -> None:
        self.write_deviation(GOOD_FILE.replace("## Revisit when", "## Later"))
        errors = registry_errors(self.directory)
        self.assertTrue(any("## Revisit when" in e for e in errors))

    def test_bad_metadata_fails(self) -> None:
        cases = (
            ("Status: active", "Status: paused", "Status:"),
            ("Owner: morgan", "Owner: quinn", "Owner:"),
            ("Date: 2026-12-23", "Date: 2026-13-45", "Date:"),
            ("Date: 2026-12-23", "Date: yesterday", "Date:"),
            ("Scope: scripts/check_pr_body.py", "Scope:", "Scope:"),
        )
        for old, new, needle in cases:
            with self.subTest(needle=needle, new=new):
                self.write_deviation(GOOD_FILE.replace(old, new))
                errors = registry_errors(self.directory)
                self.assertTrue(any(needle in e for e in errors))

    def test_overlong_file_fails(self) -> None:
        self.write_deviation(GOOD_FILE + "filler line\n" * MAX_LINES)
        errors = registry_errors(self.directory)
        self.assertTrue(any("under 50" in e for e in errors))

    def test_nonexistent_scope_path_fails(self) -> None:
        text = GOOD_FILE.replace("Scope: scripts/check_pr_body.py", "Scope: scripts/no_such_script_gma764.py")
        errors = scope_errors(text, "001-synthetic-example.md", ROOT)
        self.assertTrue(any("scripts/no_such_script_gma764.py" in e for e in errors))


class PiiGuardTests(unittest.TestCase):
    def test_synthetic_leaks_are_flagged(self) -> None:
        cases = (
            ("Ping client@mail.example.org for the file.", "non-example email"),
            ("Call the client at 801-555-1234 today.", "phone number"),
            ("Contact id 12345678-1234-1234-1234-123456789abc on file.", "UUID id"),
            ("Key sk-abcdefgh12345678 appears in the log.", "secret token"),
            ("Connect with postgresql://user@localhost/db now.", "database URL"),
            ("The file is at 123 Example Street, Salt Lake City.", "street address"),
        )
        for line, kind in cases:
            with self.subTest(kind=kind):
                self.assertIn(f"fixture.md: {kind}", pii_errors(line + "\n", "fixture.md"))

    def test_synthetic_placeholders_are_allowed(self) -> None:
        lines = (
            "Placeholder mail client@example.test and info@example.com are fine.",
            "Date: 2026-12-23 and the ticket GMA-764 are fine.",
            "The scripts/check_pr_body.py path and Cargo.lock are fine.",
            "Do not fix the 2 copies this way.",
            "Use 1 st choice.",
        )
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(pii_errors(line + "\n", "fixture.md"), [])


if __name__ == "__main__":
    unittest.main()
