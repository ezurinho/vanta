# Releases

GitHub release titles use `VANTA X.Y.Z`; tags use `vX.Y.Z`. The current release
is **v0.4.1**, built from `4c3d09735e94`.

## Tags

| Tag | Commit | GitHub release |
| --- | --- | --- |
| v0.4.1 | `4c3d09735e94` | VANTA 0.4.1 (unsigned Windows preview), latest |
| v0.4.0 | `802660e64576` | none; source-only tag |
| v0.3.7 | `1af973aaec2a` | VANTA 0.3.7 (unsigned Windows preview), prerelease |
| v0.3.6 | `3d5ea69d4ee4` | VANTA 0.3.6 (unsigned Windows preview), prerelease |
| v0.3.5 | `fe01143aa30d` | VANTA 0.3.5 (unsigned Windows preview), prerelease |
| v0.3.4 | `67b703908658` | VANTA 0.3.4 (unsigned Windows preview), prerelease |
| v0.3.3 | `5b5b094453cc` | VANTA 0.3.3 (unsigned Windows preview), prerelease |
| v0.3.2 | `11d89ef74ec9` | VANTA 0.3.2 (unsigned Windows preview), prerelease |
| v0.3.1 | `af40f28c5126` | VANTA 0.3.1 |
| v0.3.0 | `b16ed075cb70` | VANTA 0.3.0 |

All ten tags already use `vX.Y.Z`; none had spaces or the old brand in its tag
name, so no tag was renamed. Rewriting published tags would break the commits
and downloads people already have.

## Naming and assets

The 0.3.0 and 0.3.1 release titles and notes now use VANTA. Their binary and
zip assets keep the filenames they were published with, so existing download
URLs and SHA256 lines still resolve; those assets are not rebuilt or renamed.
The 0.4.1 release has VANTA asset names and a clean VANTA title and body.

There is no 0.5.1 release or tag. The next released version will use the same
`vX.Y.Z` tag and `VANTA X.Y.Z` title rule.
