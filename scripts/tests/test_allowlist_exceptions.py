"""Tests for scripts/check_allowlist_exceptions.py (GMA-761, strake copy).

Fixtures are built in temp dirs and every run pins --today, so nothing
expires as real time moves. main(argv) runs in-process; no network.
"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def _repo_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "scripts" / "check_allowlist_exceptions.py").is_file():
        return cwd
    return Path(__file__).resolve().parents[2]


ROOT = _repo_root()


def _load_checker():
    if sys.path[:1] != [str(ROOT)]:
        sys.path.insert(0, str(ROOT))
    from scripts import check_allowlist_exceptions

    return check_allowlist_exceptions


cae = _load_checker()

TODAY = "2026-12-23"
TODAY_DATE = date(2026, 12, 23)
PREFIX = "allowlist-exceptions.json:"


def valid_entry(**overrides: object) -> dict:
    entry: dict[str, object] = {
        "id": "sample-lint-exception",
        "tool": "ruff",
        "kind": "lint",
        "path": "scripts/sample_tool.py",
        "reason": "Sample exception fixture",
        "approved-by": "morgan",
        "until": "2027-03-31",
    }
    entry.update(overrides)
    return entry


def registry_payload(entries: list[dict], rows: list[dict] | None = None) -> dict:
    return {"version": 1, "exceptions": entries, "registered_allowlists": rows or []}


def run_checker(*args: str) -> subprocess.CompletedProcess[str]:
    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cae.main(list(args))
    except SystemExit as exc:
        code = int(exc.code or 0)
    return subprocess.CompletedProcess(list(args), code, out.getvalue(), err.getvalue())


def run_payload(payload: dict, today: str = TODAY, root: Path | None = None) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        registry = base / "allowlist-exceptions.json"
        registry.write_text(json.dumps(payload), encoding="utf-8")
        return run_checker("--root", str(root or base), "--registry", str(registry), "--today", today)


class ExpiryWindowTests(unittest.TestCase):
    def test_valid_entry_with_future_until_passes(self) -> None:
        result = run_payload(registry_payload([valid_entry()]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (1 exceptions)")
        self.assertEqual(result.stderr, "")

    def test_until_equal_to_today_is_still_valid(self) -> None:
        result = run_payload(registry_payload([valid_entry(until=TODAY)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_until_yesterday_reports_expired_only(self) -> None:
        result = run_payload(registry_payload([valid_entry(until="2026-12-22", reason="")]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        self.assertEqual(
            lines[0],
            f"{PREFIX}sample-lint-exception: expired: until 2026-12-22 passed "
            f"(today {TODAY}); remove or renew the exception",
        )


class RequiredMetadataTests(unittest.TestCase):
    def test_missing_approved_by_is_a_finding(self) -> None:
        entry = valid_entry()
        del entry["approved-by"]
        result = run_payload(registry_payload([entry]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: missing approved-by", result.stdout)

    def test_missing_until_is_a_finding(self) -> None:
        entry = valid_entry()
        del entry["until"]
        result = run_payload(registry_payload([entry]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: missing until", result.stdout)

    def test_missing_reason_is_a_finding(self) -> None:
        entry = valid_entry()
        del entry["reason"]
        result = run_payload(registry_payload([entry]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: missing reason", result.stdout)

    def test_unknown_approver_is_rejected(self) -> None:
        result = run_payload(registry_payload([valid_entry(**{"approved-by": "someone-else"})]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-lint-exception: approved-by must be morgan or tom, got "someone-else"',
            result.stdout,
        )

    def test_approver_comparison_is_case_insensitive(self) -> None:
        result = run_payload(registry_payload([valid_entry(**{"approved-by": "Morgan"})]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_tom_is_an_accepted_approver(self) -> None:
        result = run_payload(registry_payload([valid_entry(**{"approved-by": "tom"})]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_allowed_approvers_constant_is_pinned(self) -> None:
        self.assertEqual(cae.ALLOWED_APPROVERS, frozenset({"morgan", "tom"}))

    def test_allowed_kinds_constant_is_pinned(self) -> None:
        self.assertEqual(cae.ALLOWED_KINDS, frozenset({"lint", "test", "ci"}))


class UntilFormatTests(unittest.TestCase):
    def test_bad_until_formats_are_rejected(self) -> None:
        for value in ("2027-02-30", "2027-3-1", "03/31/2027", "not-a-date"):
            with self.subTest(value=value):
                result = run_payload(registry_payload([valid_entry(until=value)]))
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(
                    f'{PREFIX}sample-lint-exception: until must be YYYY-MM-DD, got "{value}"',
                    result.stdout,
                )

    def test_bad_kind_is_rejected(self) -> None:
        result = run_payload(registry_payload([valid_entry(kind="format")]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: kind must be lint, test, or ci", result.stdout)

    def test_duplicate_id_is_a_finding(self) -> None:
        result = run_payload(registry_payload([valid_entry(), valid_entry()]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-lint-exception: duplicate id "sample-lint-exception"',
            result.stdout,
        )

    def test_bad_id_is_rejected(self) -> None:
        result = run_payload(registry_payload([valid_entry(id="Bad_ID")]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}Bad_ID: id must match ^[a-z0-9]+(-[a-z0-9]+)*$", result.stdout)


class RegisteredAllowlistTests(unittest.TestCase):
    def test_registered_row_without_exception_entry_is_a_finding(self) -> None:
        rows = [{"id": "ghost-allowlist", "path": "scripts/sample_tool.py", "symbol": "ALLOW"}]
        result = run_payload(registry_payload([], rows))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}ghost-allowlist: registered allowlist "ghost-allowlist" '
            "has no exception entry with approved-by and until",
            result.stdout,
        )

    def test_registered_row_with_matching_file_and_symbol_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tool.py").write_text("ALLOWLIST = []\n", encoding="utf-8")
            entry = valid_entry(id="sample-registered", path="tool.py")
            rows = [{"id": "sample-registered", "path": "tool.py", "symbol": "ALLOWLIST"}]
            result = run_payload(registry_payload([entry], rows), root=root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_registered_symbol_missing_is_a_finding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tool.py").write_text("OTHER = []\n", encoding="utf-8")
            entry = valid_entry(id="sample-registered", path="tool.py")
            rows = [{"id": "sample-registered", "path": "tool.py", "symbol": "ALLOWLIST"}]
            result = run_payload(registry_payload([entry], rows), root=root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-registered: registered allowlist "sample-registered" path or symbol not found',
            result.stdout,
        )

    def test_registered_row_without_symbol_is_a_usage_error(self) -> None:
        result = run_payload(registry_payload([], [{"id": "sample-registered", "path": "tool.py"}]))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registered_allowlists rows must have non-empty symbol", result.stderr)


class UsageErrorTests(unittest.TestCase):
    def test_invalid_json_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "allowlist-exceptions.json"
            registry.write_text("{not json", encoding="utf-8")
            result = run_checker("--root", tmp, "--registry", str(registry), "--today", TODAY)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registry is not valid JSON:", result.stderr)

    def test_top_level_list_exits_2_with_exact_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "allowlist-exceptions.json"
            registry.write_text("[]", encoding="utf-8")
            result = run_checker("--root", tmp, "--registry", str(registry), "--today", TODAY)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr.strip(), "registry top-level JSON must be an object")

    def test_missing_registry_exits_2_with_exact_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no_such_registry.json"
            result = run_checker("--root", tmp, "--registry", str(missing), "--today", TODAY)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"registry not found: {missing}", result.stderr)

    def test_invalid_today_exits_2(self) -> None:
        for bad_today in ("2026-02-30", "12/23/2026", "not-a-date"):
            with self.subTest(today=bad_today):
                result = run_payload(registry_payload([valid_entry()]), today=bad_today)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class EmptyRegistryTests(unittest.TestCase):
    def test_empty_lists_pass_with_zero_count(self) -> None:
        result = run_payload(registry_payload([]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (0 exceptions)")

    def test_missing_row_lists_default_to_empty(self) -> None:
        result = run_payload({"version": 1})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (0 exceptions)")


class ParseAndExpiryHelperTests(unittest.TestCase):
    def test_parse_iso_date_accepts_exact_dates_only(self) -> None:
        self.assertEqual(cae.parse_iso_date("2027-03-31"), date(2027, 3, 31))
        for value in (None, 20270331, "", "2027-3-1", "2027-02-30", " 2027-03-31"):
            with self.subTest(value=value):
                self.assertIsNone(cae.parse_iso_date(value))

    def test_is_expired_boundaries(self) -> None:
        self.assertTrue(cae.is_expired({"until": "2026-12-22"}, TODAY_DATE))
        self.assertFalse(cae.is_expired({"until": TODAY}, TODAY_DATE))
        self.assertFalse(cae.is_expired({"until": "2026-12-24"}, TODAY_DATE))
        self.assertFalse(cae.is_expired({}, TODAY_DATE))

    def test_default_today_is_current_utc_date(self) -> None:
        entry = valid_entry(until=datetime.now(timezone(timedelta(0))).date().isoformat())
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "allowlist-exceptions.json"
            registry.write_text(json.dumps(registry_payload([entry])), encoding="utf-8")
            result = run_checker("--root", tmp, "--registry", str(registry))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class CommittedRegistryTests(unittest.TestCase):
    def test_committed_registry_passes(self) -> None:
        result = run_checker("--root", str(ROOT))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (0 exceptions)")

    def test_committed_registry_shape(self) -> None:
        data = json.loads((ROOT / "allowlist-exceptions.json").read_text(encoding="utf-8"))
        self.assertEqual(data, {"version": 1, "exceptions": [], "registered_allowlists": []})


class SubprocessSmokeTests(unittest.TestCase):
    def test_cli_runs_from_repo_root(self) -> None:
        proc = subprocess.run(
            [sys.executable, "scripts/check_allowlist_exceptions.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stdout.strip(), "allowlist-exceptions: OK (0 exceptions)")


if __name__ == "__main__":
    unittest.main()
