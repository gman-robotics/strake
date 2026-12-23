# Strake

Scope is this repository. Do not change branch protection, secrets, or other repositories.

## Checks

These jobs block a pull request. A skip or an advisory result is not a pass.

- `fmt, clippy, test`
- `verify-strake skill`, which runs `.cursor/skills/verify-strake/scripts/verify.sh`
- `ub-gates`. Crapper fails a new or changed function whose CRAP is not under 10, and a pre-existing at-or-over-threshold function whose score rose. Untouched pre-existing debt is reported and does not fail. Dryer fails changed code at similarity 0.8 or higher. A mutator timeout fails. A surviving mutant fails.
- `pr-body` runs `scripts/check_pr_body.py` on pull requests. Every heading in `.github/pull_request_template.md` must be present and non-empty. It then runs `scripts/check_pr_body_runtime.py` (GMA-760): under `## Evidence`, the `Local test runtime:` and `Local build runtime:` lines must show seconds with a baseline measured on main, and a regression over 25% fails. Budgets live in `docs/policy/runtime-budget.json`.
- `guardrails` runs strict ruff and mypy on the repo-owned Python scripts (`scripts/check_pr_body.py`, `scripts/check_pr_body_runtime.py`, `scripts/check_allowlist_exceptions.py`, `scripts/check_doc_code_drift.py`, `scripts/tests`). The hub-synced `scripts/ub_changed_scope.py` is excluded. It also runs `scripts/check_allowlist_exceptions.py` and `scripts/check_doc_code_drift.py`.

## Guardrail records

- `allowlist-exceptions.json` records every lint/test/CI allowlist exception. Each entry needs `approved-by: morgan` or `tom` and a UTC `until: YYYY-MM-DD`; an expired entry fails CI. The list starts empty.
- `docs/deviations/` holds one numbered file per intentional divergence. Before reverting behavior that looks wrong, list `docs/deviations/[0-9]*.md` and read any file whose `Scope:` covers the area. The schema and zero-PII rules are in `docs/deviations/README.md`.
- `scripts/check_doc_code_drift.py` fails when docs or skill files reference repo paths that do not exist. Planning records under `docs/plans/` and runtime proof under `.cursor/skills/verify-strake/evidence/` are out of scope.

## Evidence

The comment `prove-it-works evidence @<head SHA>` records the commands, the test count, the verify-strake tail, the ub-gates summary table, and a before/after for each behavior the diff changes. The PR body's `## Evidence` section also carries the local test and build runtime lines described above.
