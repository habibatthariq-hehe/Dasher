# Substrate Vulnerability Scan: Dasher Manager (2026-12-13)

## Coverage table

| # | Pattern | Verdict | Evidence |
|---|---|---|---|
| 1 | Arithmetic Overflow | `n/a` | No Rust/FRAME code exists in this repo to contain `Balance` arithmetic: `find . -name "*.rs"` (excluding `.venv`, `node_modules`, `dist-deb`) returns nothing, and no `Cargo.toml` exists outside vendored trees. |
| 2 | Don't Panic | `n/a` | There are no pallets or dispatchables that could panic: no `pallets/` or `benchmarking.rs` present, and a marker search for `#[pallet`, `DispatchResult`, `StorageValue` across backend, frontend, scripts, packaging, and tests returns nothing. |
| 3 | Weights and Fees | `n/a` | No extrinsics, fees, or benchmarking framework exist: no `runtime/lib.rs`, no `#[pallet::weight]`, no Cargo manifests at all. |
| 4 | Verify First, Write Last | `n/a` | Version-scoped pattern (pre-v0.9.25 transactional storage): this repo has no Substrate runtime of any version, so there is no pallet storage whose writes could persist on error. |
| 5 | Unsigned Transaction Validation | `n/a` | This pallet accepts no unsigned transactions because there are no pallets or extrinsics; the equivalent auth surface (cookie sessions and scoped API tokens) was covered in `CODE-REVIEW-2026-12-13.md`, not by FRAME unsigned-transaction rules. |
| 6 | Bad Randomness | `n/a` | No `pallet_randomness_collective_flip` or BABE randomness exists to misuse: marker search for `pallet_randomness`, `pallet_babe`, `substrate`, and `polkadot` returns nothing; runtime randomness in this codebase is Python `secrets`, reviewed in the secure workflow report. |
| 7 | Bad Origin | `n/a` | No `ensure_signed`/`ensure_root` origins exist because there is no FRAME code; authorization here is FastAPI RBAC (`require_roles`), reviewed in `CODE-REVIEW-2026-12-13.md`. |

A table with fewer than 7 rows would be an incomplete scan. All 7 rows
above carry a verdict, per the skill's reporting requirement. There are
no `found` findings to write up below the table, because patterns 1-7 are
FRAME-specific and this target contains no FRAME code.

## Step 1: Platform identification

Result: Dasher Manager is not a Substrate chain, parachain, pallet, or
smart-contract project. It is a Python (FastAPI) plus TypeScript (React)
Linux server administration platform: an unprivileged backend, a root
agent behind a Unix socket, Kea/ISC DHCP and BIND9 adapters, and a
WireGuard manager (see `README.md` and `docs/ARCHITECTURE.md`).

Evidence, all searched directly on 2026-12-13:

- `find . -name "*.rs"` excluding `.venv/`, `frontend/node_modules/`, and
  `dist-deb/`: no files.
- `find . -name "Cargo.toml"` with the same exclusions: no files; no
  `Cargo.lock` either.
- No `pallets/` directory, no `runtime/` directory, no `benchmarking.rs`.
- Marker search for `frame_support`, `frame_system`, `#[pallet`,
  `DispatchResult`, `StorageValue`, `StorageMap`, `ensure_signed`,
  `ensure_root`, `pallet_randomness`, `pallet_babe`, `substrate`,
  `polkadot`, `parachain` across `backend`, `frontend/src`, `scripts`,
  `packaging`, `tests`, and `shared`: no matches.
- Root manifests are `pyproject.toml` (project `dasher-manager`, version
  0.2.0) and `frontend/package.json`; neither references Substrate,
  pallets, or FRAME.
- Substrate version question (pattern 4): not applicable, because there is
  no Substrate runtime whose version could be checked against v0.9.25.

## Steps 2-7: not executable on this target

- Step 2 (dispatchable analysis): there are no `#[pallet::call]`
  functions to check for checked arithmetic, panics, weights, origins,
  or validate-before-write ordering.
- Step 3 (panic sweep): `pallets/` does not exist; the Rust patterns
  (`unwrap()`, `expect(`, array indexing, `as uNN` casts) have no Rust
  files to occur in.
- Step 4 (arithmetic safety): same, no Rust sources; no `checked_add` /
  `saturating_*` call sites and no direct `Balance` operators.
- Step 5 (weight analysis): `cargo test --features runtime-benchmarks`
  cannot run; there is no Cargo workspace and no benchmarking feature.
- Step 6 (origin review): no `ensure_signed`/`ensure_root` call sites
  exist anywhere in the tree.
- Step 7 (testing review): no `cargo test`, `test-fuzz`, or `try-runtime`
  surface exists. Testing for this codebase is the Python unittest suite
  and Vitest/Playwright, already reported in the workflow and code
  review documents in this folder.

## What this scan does and does not claim

This is a verified-not-applicable result, not a glance. Every pattern
was decided from searches a reader can repeat (listed above), and each
`n/a` carries its one-clause reason in the table as the skill requires.
It makes no claim about the security of the actual Dasher codebase,
which is covered by the platform-appropriate reviews in this directory:
`REPORT-2026-12-13.md` (secure workflow, bandit/pip-audit/npm audit),
`CODE-REVIEW-2026-12-13.md` (taint-to-sink review), and
`SHARP-EDGES-2026-12-13.md` (misuse-resistance analysis). If a future
contribution adds a Substrate pallet or a Rust component to this repo,
this scan should be re-run against that code with the full dispatchable
checklist from the skill.
