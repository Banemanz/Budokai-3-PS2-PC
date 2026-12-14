# Budokai 3 PC Recomp — playable USA proof of concept

**Status: Playable on Windows x64 — early proof of concept, limited testing.** The game successfully boots and reaches playable combat using the default recompilation build. Training Mode against a CPU opponent has been tested by the project owner. This is not yet a fully validated port. The static translator/runtime and matching-decompilation repository are fetched on the first build. No copyrighted game ELF, ISO, generated game code, assets, BIOS, or precompiled game executable are included.

## Gameplay testing and performance

Initial hands-on testing by the project owner confirmed:

- Successful boot and entry into gameplay.
- Playable Training Mode against a CPU opponent.
- Reported stable 60 FPS at 4K on an AMD Ryzen 5 5600X and NVIDIA GeForce RTX 3060 Ti, with approximately 16% CPU utilization (as reported by RivaTuner) and typically around 30% GPU utilization, peaking at roughly 50% during the tested session.

These are preliminary observations, not comprehensive benchmarks or compatibility guarantees. Story/Dragon Universe, other modes, extended sessions, saving/loading, and broad character/stage coverage have not been extensively validated. Linux gameplay and Vita compatibility are not confirmed by this PC test. Bug reports and further testing are welcome.

## Windows x64 — quick start

1. Extract the entire archive to a short writable path, e.g. `C:\B3PC`.
2. Put your own uncompressed USA Budokai 3 ISO in the folder containing `Build.cmd`. It must boot `SLUS_209.98` and contain the exact ELF below. The loose executable is optional; if present, it must match the ISO byte-for-byte.
3. Double-click `Build.cmd`. It downloads the two upstream projects and the upstream portable toolchain, imports matching-decompilation symbols/addresses, runs the native AOT/exploration build, and attempts to launch the result. Internet access and enough free space for tools and generated code are needed for the first build. The default build has reached playable Training Mode in initial Windows testing; other systems and configurations may still encounter issues.
4. After a successful build, use `Play.cmd`. The selected ISO stays outside the generated executable and is opened directly at launch. If several matching ISOs are present, drag the intended ISO onto the desired `.cmd` instead.

| Launcher | Purpose |
| --- | --- |
| `Build.cmd` | Default metadata-assisted native build with discovery/exploration; launch on successful build. |
| `Build_Fast.cmd` | Skip exploration for a quicker initial compilation. May leave indirect targets unresolved. |
| `Build_Conservative.cmd` | Map-only seeds and original ELF as translator input; diagnostic fallback. |
| `Play.cmd` | Run a completed native build with the adjacent or explicitly selected ISO. |
| `Inspect_ISO.cmd` | Validate ISO and exact ELF identity (requires portable Python from build setup). |
| `Smoke_Test.cmd` | Attempt a 600-frame headless run with separate memory card, frame capture and missing-entry log. |
| `Collect_Logs.cmd` | Create `logs/diagnostics.zip` with text diagnostics, symbol map and build metadata. Review personal paths before sharing. |

The final executable is expected at `upstream/ps2-native-recomp/build/native-budokai3-usa/ps2run.exe`; it is managed by the upstream build and normally launched through `Play.cmd`. Keep its associated runtime files. No emulator frontend is required, but the upstream runtime still emulates PS2 subsystems such as GS/VU/IOP.

## Linux x86-64

With Python 3.10+, Bash, network access and the upstream project's documented native dependencies installed:

```bash
chmod +x *.sh
./build.sh
./play.sh
./smoke.sh
```

Explicit ISO: `./build.sh --iso '/path/to/Budokai 3.iso'`. Optional switches: `--fast`, `--named-only`, `--raw-analysis`, `--jobs 6`, `--frames 3600`, `--rounds 8`. `python3 tools/b3.py build` builds without immediately launching. See upstream documentation for required native libraries. Windows portable provisioning is not used on Linux.

## Exact target

- Serial: `SLUS_209.98`, original USA revision
- ELF length: 3,605,552 bytes
- SHA-256: `c9e0dc83c434edd6021d88ab38f1b5d2c3cdc2f34e4f438c658e34259699d1b1`
- MD5: `a0d2708790227c28cd770a05b3d8af28`
- Entry point: `0x00100008`
- EE text: `0x00100000` through `0x00310908` (exclusive end, from matching-decompilation layout)

The validator intentionally rejects alternate executable revisions, modified ELFs, CHD and compressed disc images. It validates the root boot files and executable, **not the entire disc's asset integrity**. No original ISO bytes are modified.

## Hybrid implementation

`tools/b3.py` imports all function-typed maps referenced by the exact Splat config, plus address-bearing C declarations/calls and `INCLUDE_ASM` hints. It checks alignment and EE text bounds and records provenance. The importer does not assume every inferred target is correct or every function is recovered.

The builder produces a separate analysis ELF with `.text`, `.symtab`, `.strtab` and data/BSS sections, while leaving the original program headers and loaded bytes unchanged. A guarded, idempotent change to the upstream `port.sh` invokes the translator with this analysis ELF. Runtime boot, disc exploration and ISO access continue to use the exact original `core.elf`. This is a genuine input to the translator, not a symbol-only sidecar. Existing discovered entry points are merged with imported seeds. Recovered C implementations themselves are not compiled into the host runtime yet: doing that safely requires explicit PS2 ABI and hardware-interface adapters.

## If it fails

Check `logs/build.log`, `logs/play.log` and `logs/smoke.log`. Run `Collect_Logs.cmd` and provide `logs/diagnostics.zip` after reviewing it. If the upstream translator rejects the analysis metadata or the interface guard stops the build, try `Build_Conservative.cmd`. If the download is blocked, obtain the upstream source ZIPs yourself and extract to the exact directories under `upstream/` shown below, retaining their original folder contents; rerun Build. Do not replace your ISO or the original ELF with the analysis ELF.

## Sources and reproducibility

- Native translator/runtime: https://github.com/exoteric33/ps2-native-recomp
- Game-specific matching decompilation: https://github.com/manumastro/Budokai3Decomp
- First-run sources currently track `main`, not a pinned commit. Source ZIP SHA-256 is recorded at `upstream/<repo>/.b3-source.json`; keep the fetched source trees to reproduce the exact build. Existing valid trees are not automatically updated. Upstream licenses and notices remain with downloaded trees.
- Build metadata and symbol provenance live in `upstream/ps2-native-recomp/games/budokai3-usa/`.
- The `new chat/` directory documents the next engineering pass and verification status.

## Build-tool validation and subsequent gameplay testing

13 Python tests passed on Linux using the actual uploaded ELF and synthetic disc/decomp fixtures. The original ELF was verified by hash, and Linux `readelf` accepted the constructed analysis ELF, including `.text` and function symbols. The end-to-end build/launch orchestration test used mocked translator and runner processes, **not actual PS2 gameplay**. GitHub DNS/network access was unavailable in the original execution sandbox, and no full game ISO was supplied there. Subsequent hands-on Windows testing by the project owner confirmed a successful real build, boot and playable Training Mode against a CPU opponent, as described above. Wider gameplay coverage, Linux execution and Vita performance remain unverified. Further game-specific fixes may still be necessary.
