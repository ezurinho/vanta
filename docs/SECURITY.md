# Security

VANTA runs locally and has no server listener. The app opens no socket, so
there is no bind address, CORS policy or remote authentication to configure.
Update archives are extracted by `vanta/core/updates.py`, which rejects parent
segments, absolute paths, drive prefixes and symlinks before writing anything.
Playstyle documents pass through the AST and restricted-builtin checks in
`vanta/core/sandbox.py`. Subprocesses use argument lists, never a shell.

## Repository hygiene

`.gitignore` keeps local environment files (`/.env.*`, `config/*.env`),
generated databases (`*.db`, `*.sqlite`, `*.sqlite3`, `data/`), logs, build
output and virtual environments out of the tree. `.env.example` is the only
environment file that may be tracked. No database, log or environment file is
tracked today.

Tracked files and history were scanned for AWS keys, private keys, GitHub,
GitLab, Slack, Google, OpenAI and Stripe tokens. No credential was found. This
is a pattern scan, not an entropy scan: `gitleaks` and `trufflehog` are not
part of the gate.

## Dependency audit gap

`pyproject.toml` declares minimum ranges for the base, live, GPU and training
extras. The project has no supported lock or constraints workflow, and the
release executable is built from the Windows packaging environment rather than
from a reproducible lock. A local virtual-environment audit therefore does not
prove the dependency set that ships, and adding a generated lock here would
change the installation workflow without being exercised by the release gate.

Until a lock file is added and used by the release build, optional runtime
dependencies must be audited in the environment that actually builds
`VANTA.exe`. This is a reproducibility gap, not a known vulnerability.
