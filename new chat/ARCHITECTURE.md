# Current architecture and integration contract

```text
user ISO (read-only)
  -> ISO9660 root/BOOT2/exact SHA-256 validation
  -> original core.elf (byte-identical copy)
  -> matching Splat maps + address-named source hints
  -> entries.txt + b3-symbols.json/tsv + b3-analysis.elf
  -> guarded upstream port.sh AOT invocation
  -> native C++ build and optional upstream exploration
  -> ps2run executable + explicit --disc path + game-dir + memory card
```

## Implementation details

- `ISO`: uses 2048-byte ISO9660 primary volume descriptors, dual-endian extent validation, and reads only the root boot files. Duplicate relevant records, invalid extents and unsupported multi-extent boot files fail closed. The loose ELF is optional and must equal the ISO ELF.
- `collect_symbols`: reads the `symbol_addrs_path` array from `config/SLUS_209.98.yaml`, not arbitrary region maps. Only `type:func` entries and address-named source hints are included. Addresses outside `[0x100000,0x310908)` or misaligned are rejected. Provenance/confidence are retained. No complete function-size recovery is attempted.
- `make_analysis_elf`: appends a genuine ELF32 section and symbol table. The original loaded bytes and program headers are unchanged; only section header location/count metadata is replaced. New `STT_FUNC` symbols use size zero because extents are unknown. The broad original WAX PT_LOAD segment is deliberately not split, so do not claim a proven strict execute/data separation.
- `wire_analysis_input`: changes the single upstream anchor `"$tools/eerecomp" "$elf" --entries` to `"$tools/eerecomp" "${B3_ANALYSIS_ELF:-$elf}" --entries`. The fallback uses the original ELF. It refuses unknown upstream invocation shapes instead of silently applying a brittle replacement. No runtime C++ is changed by this builder.
- `merge_entries`: canonicalizes address tokens, retains non-imported existing entries, and replaces previous imported seeds. Changing mode can remove an old imported seed even if exploration independently rediscovered it; upstream exploration can rediscover it again. Named-only/raw-analysis is intended as a diagnostic fallback.
- `stage`: builds in a game-specific upstream directory; stale ISO links are removed only when clearly links. Independent cached ISOs are never silently deleted. Original ISO remains read-only.
- `build`: invalidates the success manifest before starting, calls upstream `port.sh` with `--native-only`, and records the resulting runner hash and metadata. A successful compiler exit is not gameplay verification.
- `play`: verifies the manifest and original ELF, invokes `ps2run` with explicit `--disc`, `--game-dir`, and `--memcard`. Smoke runs use a separate memory card and record frames/misses.
- `diagnose`: extracts possible guest PCs from error lines and maps exact or nearby imported symbols. Nearby results are not verified function extents or call stacks.

## Actual source contracts reviewed

- https://github.com/exoteric33/ps2-native-recomp/blob/main/scripts/port.sh — `core.elf`, native-only/exploration options, `eerecomp --entries`, generated executable layout.
- https://github.com/exoteric33/ps2-native-recomp/blob/main/scripts/portable.ps1 — upstream Windows portable tool provisioning.
- https://github.com/exoteric33/ps2-native-recomp/blob/main/recomp/elf.cpp — ELF program/section/symbol ingestion; `.text` and `STT_FUNC` metadata.
- https://github.com/manumastro/Budokai3Decomp/blob/main/config/SLUS_209.98.yaml — exact USA layout and function symbol maps.

The public source interface was inspected through web retrieval. Full source trees could not be cloned or built inside the network-restricted container. The local builder downloads both repositories on the user's machine. Source ZIPs from mutable `main` are logged by digest, not independently pinned at delivery. Do not assume every later upstream version is compatible.
