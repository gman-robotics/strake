# DEV-001: CI Rust toolchain is pinned to exactly 1.83.0

Status: active
Owner: morgan
Date: 2026-12-23
Scope: .github/workflows/ci.yml

## Intentional behavior

Every CI job that needs Rust installs toolchain `1.83.0` exactly
(`rustup toolchain install 1.83.0` and `rustup default 1.83.0`). The pin looks
stale next to newer stable releases, and that is deliberate.

## Why

Golden expectations, clippy `-D warnings`, and the ub-gates toolchain all
depend on one exact compiler version. A floating `stable` channel would drift
diagnostics and lint results between runs.

## Do not revert

Do not bump, unpin, or float the Rust toolchain in CI without owner approval.
Do not replace the exact version with `stable` or a version range.

## Revisit when

An owner approves a toolchain upgrade and the golden expectations, clippy
baseline, and ub-gates pins move together with it.
