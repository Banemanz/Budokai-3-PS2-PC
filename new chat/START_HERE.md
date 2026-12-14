# Budokai 3 PC Recomp — continuation handoff

Read `../README.md`, `ARCHITECTURE.md`, `VALIDATION.md`, `../tools/b3.py`, `../tools/windows.ps1`, and `../tests/test_b3.py` before modifying anything. Work from the exact source trees downloaded into `upstream/`, not a guessed or unrelated revision. Read all relevant upstream Markdown files and the actual build/runtime code. Do not report boot success from the mocked test.

## Objective

Get original USA Budokai 3 (`SLUS_209.98`) running natively on x86-64 Windows/Linux as a proof of concept before any Vita-specific work. The adjacent user-owned ISO supplies assets and IOP modules. Use native-recomp for execution, matching-decomp symbols for analysis, then carefully integrate verified recovered C functions where they demonstrably improve correctness or performance. Maintain one-click Windows build, no overwrite of ISO, useful logs, and portable source. No remote GitHub changes were made by this package.

## First user test

Run `Build.cmd` with the ISO next to it. If there is a build/runtime failure, collect `logs/diagnostics.zip` using `Collect_Logs.cmd`. If the runner starts, use `Smoke_Test.cmd` to capture initial frames and missing targets, then test title/menu/training manually. Distinguish AOT dispatch misses, guest syscall failures, VIF/VU/GS errors, IOP/SIF/CDVD errors and actual graphics/output failures. Fix the first reproducible blocker rather than adding speculative patches.

## Priority queue

1. Confirm exact upstream revisions via `.b3-source.json`; archive/pin source hashes and inspect the complete actual trees.
2. Run real Linux/Windows builds. Confirm `entries.txt` format, the analysis ELF hook, compiler output, produced executable, runtime dependencies and direct ISO mounting with paths containing spaces.
3. Compare initial translation coverage and actual execution misses against a raw-analysis build. Use decomp provenance to distinguish confirmed function symbols from speculative hints; avoid overstating coverage.
4. Reach first rendered frame, title screen, menus, then training battle. Keep each result independently reproducible; log frame captures and exact guest PCs.
5. Design a recovered-C integration boundary using explicit guest pointer/32-bit layout conversion, register argument/return mapping, global state mapping, floating-point semantics, and dispatch equivalence tests. Do not call recovered PS2 C directly as though it were host ABI code. Start with pure, independently verifiable functions.
6. Only after gameplay and profiling, investigate Vita: ARMv7 codegen, memory budget, VU/GS backend, native audio, IOP services, and hardware testing. Do not claim that the existing WebGPU backend can run on Vita.
