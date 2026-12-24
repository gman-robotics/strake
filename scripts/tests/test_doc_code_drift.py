"""Tests for scripts/check_doc_code_drift.py (GMA-763, strake adaptation).

Synthetic repos live in temp dirs; the real-repo smoke runs main() against
this checkout. No network, no live profile directories.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING


def _repo_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "scripts" / "check_doc_code_drift.py").is_file():
        return cwd
    return Path(__file__).resolve().parents[2]


ROOT = _repo_root()


def _load_checker():
    if sys.path[:1] != [str(ROOT)]:
        sys.path.insert(0, str(ROOT))
    from scripts import check_doc_code_drift

    return check_doc_code_drift


drift = _load_checker()

if TYPE_CHECKING:
    from scripts.check_doc_code_drift import Finding

EVIDENCE_DIR = ".cursor/skills/verify-strake/evidence/"


def write(path: Path, text: str = "placeholder\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_repo(base: Path) -> Path:
    """Synthetic strake-shaped tree with one valid target per scoped prefix."""
    root = base / "repo"
    write(root / "README.md", "# fixture repo\n")
    write(root / "AGENTS.md", "# agents\n")
    write(root / "SPEC.md", "# spec\n")
    write(root / "LOWERING.md", "# lowering\n")
    write(root / "scripts" / "check_pr_body.py", "# fixture\n")
    write(root / "crates" / "strake" / "src" / "lib.rs", "// fixture\n")
    write(root / "golden" / "add2_basic.strake", "# fixture\n")
    write(root / "errors" / "catalog.json", "{}\n")
    write(root / "docs" / "guide.md", "# guide\n")
    write(root / ".github" / "workflows" / "ci.yml", "name: CI\n")
    write(root / ".cursor" / "skills" / "verify-strake" / "scripts" / "verify.sh", "#!/bin/sh\n")
    return root


def run_main(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = drift.main(argv)
    return code, out.getvalue(), err.getvalue()


class LinkTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_repo(Path(self._tmp.name))

    def scan_text(self, text: str) -> list[Finding]:
        doc = write(self.root / "docs" / "fixture-doc.md", text)
        return drift.scan_file(doc, self.root)

    def test_valid_relative_link_passes(self) -> None:
        self.assertEqual(self.scan_text("See [guide](./guide.md).\n"), [])

    def test_broken_relative_link_fails(self) -> None:
        findings = self.scan_text("See [missing](./no-such-doc.md).\n")
        self.assertEqual([f.ref for f in findings], ["./no-such-doc.md"])
        self.assertEqual(findings[0].line, 1)
        self.assertEqual(findings[0].file, "docs/fixture-doc.md")

    def test_external_anchor_and_placeholder_links_skipped(self) -> None:
        text = (
            "[top](#top) [web](https://example.com/docs/guide.md) "
            "[mail](mailto:person@example.test) [tpl](<path>) [abs](/etc/hosts)\n"
        )
        self.assertEqual(self.scan_text(text), [])

    def test_link_fragment_and_query_stripped(self) -> None:
        self.assertEqual(self.scan_text("See [g](guide.md#section) and [g](guide.md?view=raw).\n"), [])


class TokenTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_repo(Path(self._tmp.name))

    def scan_text(self, text: str) -> list[Finding]:
        doc = write(self.root / "docs" / "fixture-doc.md", text)
        return drift.scan_file(doc, self.root)

    def test_valid_strake_prefix_tokens_pass(self) -> None:
        text = (
            "Run `scripts/check_pr_body.py`, see `crates/strake/src/lib.rs`, "
            "`golden/add2_basic.strake`, `errors/catalog.json`, "
            "`.github/workflows/ci.yml`, `.cursor/skills/verify-strake/scripts/verify.sh`.\n"
        )
        self.assertEqual(self.scan_text(text), [])

    def test_broken_backticked_path_fails(self) -> None:
        findings = self.scan_text("Run `scripts/missing.py` first.\n")
        self.assertEqual([f.ref for f in findings], ["scripts/missing.py"])

    def test_plain_prose_paths_not_scanned(self) -> None:
        self.assertEqual(self.scan_text("Run scripts/missing.py without backticks.\n"), [])

    def test_node_id_and_line_suffix_stripped(self) -> None:
        text = (
            "See `scripts/check_pr_body.py:12-20` and "
            "`crates/strake/src/lib.rs::module::item`.\n"
        )
        self.assertEqual(self.scan_text(text), [])

    def test_placeholder_tokens_skipped(self) -> None:
        text = "Patterns: `golden/*.strake`, `scripts/drive-*.sh`, `docs/deviations/[0-9]*.md`.\n"
        self.assertEqual(self.scan_text(text), [])

    def test_host_paths_and_urls_skipped(self) -> None:
        text = (
            "Targets: `~/.hermes/skills/example`, `/Users/example-user/dev/repo/scripts/x.py`, "
            "`tmg-wiki/projects/example.md`, `https://example.com/scripts/x.py`, `$HOME/scripts/x.py`.\n"
        )
        self.assertEqual(self.scan_text(text), [])

    def test_fenced_missing_script_fails_with_line_number(self) -> None:
        findings = self.scan_text("```bash\npython3 scripts/missing.py --root .\n```\n")
        self.assertEqual([f.ref for f in findings], ["scripts/missing.py"])
        self.assertEqual(findings[0].line, 2)

    def test_fenced_valid_path_passes(self) -> None:
        self.assertEqual(self.scan_text("```bash\nbash scripts/check_pr_body.py\n```\n"), [])

    def test_skill_relative_token_resolves_via_ancestor(self) -> None:
        doc = write(
            self.root / ".cursor" / "skills" / "verify-strake" / "features" / "note.md",
            "Run `scripts/verify.sh` and `scripts/check_pr_body.py`.\n",
        )
        self.assertEqual(drift.scan_file(doc, self.root), [])


class RuntimeArtifactTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_repo(Path(self._tmp.name))

    def scan_text(self, text: str) -> list[Finding]:
        doc = write(self.root / "docs" / "fixture-doc.md", text)
        return drift.scan_file(doc, self.root)

    def test_missing_evidence_dir_reference_is_skipped(self) -> None:
        text = (
            f"Proof lives under `{EVIDENCE_DIR}` and `{EVIDENCE_DIR}2026-12-23T00-00-00Z/summary.txt`.\n"
        )
        self.assertEqual(self.scan_text(text), [])

    def test_missing_evidence_dir_in_fence_is_skipped(self) -> None:
        text = f"```bash\ncat {EVIDENCE_DIR}run/summary.txt\n```\n"
        self.assertEqual(self.scan_text(text), [])

    def test_missing_evidence_link_is_skipped(self) -> None:
        doc = write(
            self.root / ".cursor" / "skills" / "verify-strake" / "note.md",
            "See [proof](evidence/2026-12-23T00-00-00Z/summary.txt).\n",
        )
        self.assertEqual(drift.scan_file(doc, self.root), [])

    def test_other_missing_cursor_path_still_fails(self) -> None:
        findings = self.scan_text("See `.cursor/skills/verify-strake/evidenz/summary.txt`.\n")
        self.assertEqual([f.ref for f in findings], [".cursor/skills/verify-strake/evidenz/summary.txt"])

    def test_evidence_markdown_files_are_not_scanned(self) -> None:
        write(
            self.root / EVIDENCE_DIR / "run" / "notes.md",
            "Use `scripts/never_ran.py`.\n",
        )
        self.assertEqual(drift.check_repo(self.root, drift.DEFAULT_EXCLUDES), [])


class ScopeAndExcludeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_repo(Path(self._tmp.name))

    def test_plans_are_excluded_by_default(self) -> None:
        write(self.root / "docs" / "plans" / "old-plan.md", "Use `scripts/never_ran.py`.\n")
        self.assertEqual(drift.check_repo(self.root, drift.DEFAULT_EXCLUDES), [])

    def test_all_scoped_surfaces_are_scanned(self) -> None:
        for name in ("README.md", "AGENTS.md", "SPEC.md", "LOWERING.md"):
            write(self.root / name, "Use `scripts/missing.py`.\n")
        write(self.root / "docs" / "guide.md", "Use `scripts/missing.py`.\n")
        write(
            self.root / ".cursor" / "skills" / "verify-strake" / "SKILL.md",
            "Use `scripts/missing.py`.\n",
        )
        findings = drift.check_repo(self.root, drift.DEFAULT_EXCLUDES)
        self.assertEqual(
            {f.file for f in findings},
            {
                "README.md",
                "AGENTS.md",
                "SPEC.md",
                "LOWERING.md",
                "docs/guide.md",
                ".cursor/skills/verify-strake/SKILL.md",
            },
        )

    def test_out_of_scope_dirs_not_scanned(self) -> None:
        write(self.root / "crates" / "NOTES.md", "Use `scripts/missing.py`.\n")
        write(self.root / "scripts" / "NOTES.md", "Use `scripts/missing.py`.\n")
        self.assertEqual(drift.check_repo(self.root, drift.DEFAULT_EXCLUDES), [])

    def test_exclude_glob_adds_to_defaults(self) -> None:
        write(self.root / "docs" / "drafts" / "wip.md", "Use `scripts/missing.py`.\n")
        findings = drift.check_repo(self.root, drift.DEFAULT_EXCLUDES)
        self.assertEqual([f.ref for f in findings], ["scripts/missing.py"])
        excludes = [*drift.DEFAULT_EXCLUDES, "docs/drafts/**"]
        self.assertEqual(drift.check_repo(self.root, excludes), [])


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_repo(Path(self._tmp.name))

    def test_clean_repo_exits_0(self) -> None:
        code, out, _ = run_main(["--root", str(self.root)])
        self.assertEqual(code, 0)
        self.assertEqual(out, "")

    def test_findings_exit_1_text_format(self) -> None:
        write(self.root / "docs" / "guide.md", "Run `scripts/missing.py`.\n")
        code, out, _ = run_main(["--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertEqual(out, "docs/guide.md:1: missing path 'scripts/missing.py'\n")

    def test_findings_exit_1_json_format(self) -> None:
        write(self.root / "docs" / "guide.md", "Run `scripts/missing.py`.\n")
        code, out, _ = run_main(["--root", str(self.root), "--format", "json"])
        self.assertEqual(code, 1)
        self.assertEqual(
            json.loads(out), [{"file": "docs/guide.md", "line": 1, "ref": "scripts/missing.py"}]
        )

    def test_missing_root_exits_2(self) -> None:
        code, _, err = run_main(["--root", str(self.root / "no-such-dir")])
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_invalid_format_exits_2(self) -> None:
        code, _, err = run_main(["--root", str(self.root), "--format", "yaml"])
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_unknown_flag_exits_2(self) -> None:
        code, _, err = run_main(["--root", str(self.root), "--bogus"])
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_help_exits_0(self) -> None:
        code, out, _ = run_main(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("--root", out)

    def test_exclude_flag_is_repeatable(self) -> None:
        write(self.root / "docs" / "drafts" / "wip.md", "Use `scripts/missing.py`.\n")
        write(self.root / "docs" / "scratch" / "wip.md", "Use `scripts/also_missing.py`.\n")
        code, out, _ = run_main(
            ["--root", str(self.root), "--exclude", "docs/drafts/**", "--exclude", "docs/scratch/**"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(out, "")


class RealRepoTests(unittest.TestCase):
    def test_real_repo_exits_0_via_main(self) -> None:
        code, out, err = run_main(["--root", str(ROOT)])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out, "")

    def test_default_root_is_this_repo(self) -> None:
        self.assertEqual(drift.DEFAULT_ROOT, ROOT)


if __name__ == "__main__":
    unittest.main()
