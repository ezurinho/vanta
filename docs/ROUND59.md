# Round 59: the Pyla harness moves into VANTA

Date: 2026-12-15

## Sources

1. GitHub Docs, **About repository redirects and archiving**: an archived
   repository is read-only and keeps its history and releases visible, which
   is the right state for a source that moved into another tree.
   <https://docs.github.com/en/repositories/archiving-a-github-repository/archiving-repositories>
2. Python Docs, **`unittest` discovery and `-m`**: a package is run with
   `python -m package.module`, so the relative imports resolve without a
   `sys.path` change in every test.
   <https://docs.python.org/3/library/unittest.html>
3. PylaAI, **PylaAI playstyles**: the playstyle is one JSON header line and a
   Python body run with empty builtins; the engine injects the names.
   <https://github.com/PylaAI/PylaAI>
4. 12-Factor App, **Config**: configuration belongs in files or the
   environment, not in code. `VANTA_CONFIG` follows that rule without changing
   the default path.
   <https://12factor.net/config>

## What changed

- `vanta/harness/` now carries the upstream harness: `check_env`, `fuzz_env`,
  `replay_logs`, `match_log`, `playstyle_chart`, `movement_chart`, `doctor` and
  the `pyla_harness` CLI. The command is `python -m vanta harness <check|fuzz|replay|validate|doctor|update>`
  and the console script is `vanta-harness`.
- The harness reads VANTA's own files: the bundled playstyle is
  `playstyles/pyla_ball_hawk.pyla`, the brawler kits come from
  `assets/roster.json`, and the release checks point at `ezurinho/vanta`.
- `tests/test_pyla_*.py` (379 tests) and `tests/fixtures/pyla/` came with it.
- `VANTA_CONFIG` selects a JSON settings file with the same keys as
  `settings.json`; unset, the default path and behaviour stay the same.
  `load_settings()` now returns the saved `theme`, so the light choice survives
  a restart.
- New tests: `tests/test_config_file.py` (8) for the config file and the theme
  round trip, and `tests/test_bench_cli.py` (4) for the synthetic bench exit
  codes and rows.
- Docs: `docs/PLAYSTYLE-HARNESS.md`, the README helper line, the playstyles
  README and `docs/VERIFY.md`.

## The old repository

`ezurinho/pyla-playstyles` is archived after this change is on `main` and the
CI is green. Its releases stay readable; the code, the tests and the playstyle
are in VANTA.
