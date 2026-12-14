# Validation report — delivery snapshot

| Layer | Status |
| --- | --- |
| Exact original user ELF | SHA-256/MD5 and load headers verified |
| ISO discovery & parsing | Tested with synthetic ISO containing original ELF |
| Wrong-region/modified ELF and invalid ISO handling | Tested |
| Decomp importer | Tested with representative synthetic symbol maps/C source; full actual tree not tested locally |
| Analysis ELF | Tested against actual ELF bytes; `readelf` recognized sections and symbols |
| Upstream patch/entry merging | Unit tested |
| Build and launch wiring | Mocked translator and runner end-to-end test passed |
| Bash wrappers | Syntax checked |
| Windows PowerShell/CMD execution | Not tested on Windows |
| Real upstream static recompilation | Not run: GitHub DNS unavailable in container |
| Real game boot or screenshots | Not run: full ISO absent, actual runtime not built |
| Vita | Not implemented |

Reproduce tests with your own exact ELF:

```bash
B3_TEST_ELF=/path/to/SLUS_209.98 python3 -m unittest discover -s tests -v
```

On Windows after provisioning Python, use PowerShell:

```powershell
$env:B3_TEST_ELF = 'C:\path\to\SLUS_209.98'
& .\upstream\ps2-native-recomp\tools\portable\python\python.exe -m unittest discover -s tests -v
```

The POSIX mock integration test is skipped on Windows by design. If the ELF is missing, the tests are skipped, not passed. The included test logs are from Linux with the real uploaded ELF; the synthetic ISO contained only boot files, never full gameplay assets. The `readelf` log represents a small sample analysis ELF, not the complete real decomp import. No fake gameplay screenshots are included.
