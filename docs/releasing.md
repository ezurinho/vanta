# Publish a release as ezurinho

Only `ezurinho` creates the GitHub release. The Windows release workflow uses
`${{ github.token }}`, and GitHub treats that token as
`github-actions[bot]`, so the workflow may build files and attach them to a
release that already exists, but it must never create the release itself.

## Before publishing

1. Bump the version in `pyproject.toml`, `vanta/__init__.py`, `.github/version`,
   `README.md`, `docs/RELEASE_NOTES.md` and `docs/RELEASES.md`.
2. Update the test and headless counts in `docs/FEATURES.md` and the README.
3. Run the clean checks and push the commit to `master`. A tag whose version
   does not match `.github/version` is refused by the release gate.

## Create the release

Authenticate a local shell as `ezurinho`:

```bash
gh auth login --hostname github.com --git-protocol https
gh auth status
gh api user --jq .login        # must print ezurinho
```

The classic token needs the `repo` scope. A fine-grained token needs
`Contents: Read and write` and `Metadata: Read`.

Create the release before starting the workflow. Replace `X.Y.Z` with the
version in `.github/version`:

```bash
gh release create vX.Y.Z \
  --repo ezurinho/vanta \
  --target master \
  --title "VANTA X.Y.Z" \
  --notes-file docs/RELEASE_NOTES.md
```

The release must already exist when the workflow runs; a missing release makes
the workflow stop before it uploads anything.

## Run the Windows release workflow

Start the workflow by hand from `master`:

```bash
gh workflow run windows-release.yml --repo ezurinho/vanta --ref master
```

The gate job runs the lint, the headless suite and the documentation checks on
Windows and Ubuntu. The release job then builds the one-file `VANTA.exe` and
the per-user installer `VANTA-Setup-X.Y.Z.exe`, checks `VANTA.exe --version`
and `VANTA.exe --ui-smoke`, writes `SHA256SUMS.txt` for `VANTA.exe`,
`VANTA-Setup-X.Y.Z.exe` and `LICENSE`, uploads those four assets to the
existing release, and replaces its title and notes with the body plus the
checksum block. The release ships no zip and no separate launcher file.

After the workflow finishes, check the author and the hashes:

```bash
gh release view vX.Y.Z --repo ezurinho/vanta --json author,tagName,assets
gh release download vX.Y.Z --repo ezurinho/vanta --dir /tmp/vanta-check
cd /tmp/vanta-check && sha256sum -c SHA256SUMS.txt
```

The `Release end to end` workflow also downloads the published `VANTA.exe` and
installer, runs the self-test and removes its temporary folder. It fires on
`release: published` once the release exists; start it by hand with
`gh workflow run release-e2e.yml --repo ezurinho/vanta -f tag=vX.Y.Z` to check
a specific release.

## Release ownership

A workflow may build files and upload them to a release that already exists.
A workflow must not create a release with `GITHUB_TOKEN`, because that author
is `github-actions[bot]`. Verify the author and every file before announcing
the release.
