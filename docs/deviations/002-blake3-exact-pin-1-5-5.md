# DEV-002: blake3 is pinned to exactly =1.5.5

Status: active
Owner: morgan
Date: 2026-12-23
Scope: crates/strake/Cargo.toml, Cargo.lock

## Intentional behavior

The `blake3` dependency is declared with an exact version requirement
(`blake3 = "=1.5.5"`), and `Cargo.lock` holds that exact version. The strict
`=` pin looks overly tight, and that is deliberate.

## Why

`use` blob hashes in golden fixtures are blake3 digests computed with this
version. An exact pin keeps the locked dependency graph and the committed
blob hashes reproducible across machines and CI runs.

## Do not revert

Do not relax `=1.5.5` to a caret or range requirement, and do not bump blake3
on its own. A version change needs owner approval and a re-bless of any
affected blob hashes.

## Revisit when

An owner approves a blake3 upgrade together with a review of the blob-hash
fixtures and the locked dependency graph.
