# Publish a release as ezurinho

The Windows workflow uses `${{ github.token }}`. GitHub treats that token as
`github-actions[bot]`. The bot can upload files, but it cannot own a release as
`ezurinho`.

Do this to publish as `ezurinho`:

```bash
gh auth login --hostname github.com --git-protocol https
gh auth status
gh api user --jq .login        # must print ezurinho
```

The classic token needs the `repo` scope. A fine-grained token needs
`Contents: Read and write` and `Metadata: Read`.

Build the files first. The Windows workflow is started by hand after the
release exists; it builds the exe, runs `--ui-smoke` and uploads the assets.
A build that cannot map a window fails before it publishes.

Then create the release. This command also creates the tag on `main`:

```bash
gh release create v0.5.37 \
  --repo ezurinho/vanta \
  --target master \
  --title "VANTA 0.5.37" \
  --notes-file docs/RELEASE_NOTES.md \
  dist/VANTA.exe dist/VANTA-0.5.37-win64.zip LICENSE SHA256SUMS.txt
```

Check the author and the hashes:

```bash
gh release view v0.5.37 --repo ezurinho/vanta --json author,tagName
gh release download v0.5.37 --repo ezurinho/vanta --dir /tmp/vanta-check
cd /tmp/vanta-check && sha256sum -c SHA256SUMS.txt
```

If the tag was already pushed, the workflow may have created the release as the
bot. In that case delete only the release (keep the tag), then run
`gh release create v0.5.37 --repo ezurinho/vanta --verify-tag ...` as
`ezurinho`. Do not change the workflow token.

## Release ownership

Only `ezurinho` creates a release. Run this step from a local shell with the
owner token. A workflow may build files and attach them to a release that
already exists. A workflow must not create a release with `GITHUB_TOKEN`,
because that author is `github-actions[bot]`.

```bash
gh release create vX.Y.Z --verify-tag --title "PRODUCT X.Y.Z" \
  --notes-file RELEASE_NOTES.txt
```

Then upload the checked assets with `gh release upload`. Verify the author and
every file before you announce the release.
