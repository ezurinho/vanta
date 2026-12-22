"""Read, verify and stage a VANTA update.

The updater is deliberately boring. It reads the latest public release,
compares versions, downloads one zip, checks the SHA-256 the release
publishes, and only then extracts it. It never runs anything it downloaded,
never deletes the app's data folder, and never applies a staged update while
a session or an armed bot is using the app.

No Tk and no Windows APIs live here: the CLI and the UI both use these
functions, and the tests use the same functions with a fake response.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Callable, Mapping

from . import ed25519

DEFAULT_REPO = "ezurinho/vanta"
RELEASE_API = "https://api.github.com/repos/%s/releases/latest"
USER_AGENT = "VANTA-updater"
REQUEST_TIMEOUT = 8
DOWNLOAD_TIMEOUT = 30
CHUNK = 64 * 1024
# A dropped connection is normal on a home line. The download resumes from
# the bytes already on disk with a Range request, up to this many attempts.
DOWNLOAD_ATTEMPTS = 4
RETRY_DELAY = 0.5
MAX_CHANGELOG = 6000
# One GitHub call per six hours is enough: a release is not a stock price,
# and an offline start must not turn the Updates page into an error report.
CACHE_MAX_AGE = 6 * 60 * 60
CACHE_SCHEMA = 2
CACHE_FILE = "latest.json"

# The Ed25519 public key that signs every release manifest from 0.8.0 on.
# The private key lives in the repository's VANTA_SIGNING_KEY secret and is
# never in the tree. A release without a valid signature is refused.
RELEASE_PUBLIC_KEY = "6a12d0c36476fcdd3b297ee5179948dc0438d8a9376a35491e5219bbfed40212"
SIGNED_FROM = "0.8.0"
MANIFEST_NAME = "release-manifest.json"
SIGNATURE_NAME = "release-manifest.json.sig"
MANIFEST_SCHEMA = 1
MANIFEST_LIMIT = 256 * 1024
SIGNATURE_LIMIT = 4096
TRIAL_FILE = "trial.json"

# User data is written under the app-data folder, not the install folder, but
# an update zip is a file from the network: never let it replace these names
# even if a release was built wrongly and put them in the archive. Bundled
# `playstyles` are program files; the user's own live in the data folder and
# are skipped by the data-dir rule below.
PROTECTED_TOP = ("settings.json", "learning.json", "profiles", "logs", "vanta-launcher.exe")

# The launcher is the stable entry point: it starts the app and waits for it
# before it swaps the payload. A release carries the same file twice so the
# app can restore a missing launcher without a new download.
LAUNCHER_NAME = "VANTA-Launcher.exe"
LAUNCHER_COPY = os.path.join("launcher", LAUNCHER_NAME)
LAUNCHED_ENV = "VANTA_LAUNCHED"
RETRY_WINERRORS = (5, 32, 33)

# Exit codes for `vanta --update --check`. They are part of the command's
# contract, so a script can tell "up to date" from "new release" without
# parsing prose.
EXIT_UP_TO_DATE = 0
EXIT_USAGE = 2
EXIT_NETWORK = 3
EXIT_RELEASE = 4
EXIT_UPDATE = 10


class UpdateError(Exception):
    """A clean failure: the caller has a sentence to show, not a traceback."""


class UpdateNetworkError(UpdateError):
    """GitHub could not be reached or answered with an error."""


class ReleaseError(UpdateError):
    """The release JSON or its download is not usable."""


class ChecksumError(ReleaseError):
    """The downloaded zip does not match the release's SHA-256."""


class SignatureError(ReleaseError):
    """The release manifest is missing, unsigned or signed by another key."""


class UpdateBlocked(UpdateError):
    """A session or an armed bot is using the app."""


@dataclass(frozen=True)
class SemVer:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()

    def __str__(self) -> str:
        text = "%d.%d.%d" % (self.major, self.minor, self.patch)
        if self.prerelease:
            text += "-" + ".".join(self.prerelease)
        return text


_VERSION_RE = re.compile(
    r"^[vV]?(\d+)\.(\d+)\.(\d+)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


def parse_version(value: object) -> SemVer | None:
    """Parse the semver forms a GitHub tag actually uses.

    Build metadata is accepted and ignored, as semver requires. A leading
    `v` is accepted because most release tags have one.
    """
    if not isinstance(value, str):
        return None
    match = _VERSION_RE.fullmatch(value.strip())
    if match is None:
        return None
    major, minor, patch, pre = match.groups()
    parts = tuple(pre.split(".")) if pre else ()
    return SemVer(int(major), int(minor), int(patch), parts)


def _compare_prerelease(left: tuple[str, ...], right: tuple[str, ...]) -> int:
    if not left and not right:
        return 0
    if not left:
        return 1  # a release is newer than any prerelease
    if not right:
        return -1
    for a, b in zip(left, right, strict=False):
        if a == b:
            continue
        a_num = a.isdigit()
        b_num = b.isdigit()
        if a_num and b_num:
            return 1 if int(a) > int(b) else -1
        if a_num != b_num:
            return -1 if a_num else 1
        return 1 if a > b else -1
    if len(left) == len(right):
        return 0
    return 1 if len(left) > len(right) else -1


def compare_versions(left: object, right: object) -> int:
    """Return 1 if left is newer, -1 if older, 0 if equal.

    Invalid versions raise `UpdateError`: treating `latest` as newer than a
    broken installed version would offer an update that cannot be trusted.
    """
    first = parse_version(left)
    second = parse_version(right)
    if first is None:
        raise UpdateError("not a semver version: %r" % (left,))
    if second is None:
        raise UpdateError("not a semver version: %r" % (right,))
    for a, b in zip(
        (first.major, first.minor, first.patch),
        (second.major, second.minor, second.patch),
        strict=True,
    ):
        if a != b:
            return 1 if a > b else -1
    return _compare_prerelease(first.prerelease, second.prerelease)


def is_newer(latest: object, current: object) -> bool:
    return compare_versions(latest, current) > 0


@dataclass(frozen=True)
class ReleaseAsset:
    name: str
    url: str
    size: int = 0
    sha256: str = ""


@dataclass(frozen=True)
class UpdateCheck:
    current: str
    version: str
    available: bool
    published: str
    changelog: str
    release_url: str
    asset: ReleaseAsset | None = None
    checksum_asset: ReleaseAsset | None = None
    manifest_asset: ReleaseAsset | None = None
    signature_asset: ReleaseAsset | None = None

    @property
    def date(self) -> str:
        return self.published[:10] if self.published else ""


@dataclass(frozen=True)
class Downloaded:
    check: UpdateCheck
    archive: str
    root: str
    sha256: str
    temp_dir: str

    def cleanup(self) -> None:
        """Remove the temporary zip and its extraction."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)


@dataclass(frozen=True)
class ApplyResult:
    version: str
    target: str
    copied: tuple[str, ...]


@dataclass(frozen=True)
class SwapResult:
    """The result of replacing the executable beside a running app."""

    ok: bool
    target: str = ""
    exe: str = ""
    error: str = ""


@dataclass(frozen=True)
class RepairResult:
    """What the startup repair found and did."""

    ok: bool
    target: str = ""
    exe: str = ""
    action: str = ""
    error: str = ""


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def normalise_repo(value: object) -> str:
    """Accept `owner/repo` or a GitHub URL; reject anything that is not one."""
    repo = str(value or "").strip()
    if repo.startswith("https://github.com/"):
        repo = repo[len("https://github.com/") :]
    elif repo.startswith("http://github.com/"):
        repo = repo[len("http://github.com/") :]
    repo = repo.rstrip("/")
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not _REPO_RE.fullmatch(repo) or ".." in repo.split("/"):
        raise UpdateError("invalid repository: %r (expected owner/repo)" % value)
    return repo


def _sha(value: object) -> str:
    """Pull a bare SHA-256 out of the shapes GitHub assets use."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if text.lower().startswith("sha256:"):
        text = text.split(":", 1)[1].strip()
    return text.lower() if _SHA_RE.fullmatch(text) else ""


def _checksum_from_text(text: str, filename: str) -> str:
    """A SHA-256 from a checksum file or a release body, for one filename."""
    target = filename.lower()
    lines = str(text or "").splitlines()
    for line in lines:
        line = line.strip()
        if not line:
            continue
        match = re.match(
            r"^(?:(?:sha-?256|hash)\s*:\s*)?([0-9a-fA-F]{64})"
            r"(?:\s+\*?(.+))?$",
            line,
            re.IGNORECASE,
        )
        if match is None:
            continue
        digest = match.group(1).lower()
        named = (match.group(2) or "").strip()
        if not named or os.path.basename(named.replace("\\", "/")).lower() == target:
            return digest
    return ""


def _asset(dict_value: Mapping) -> ReleaseAsset | None:
    name = str(dict_value.get("name") or "").strip()
    url = str(dict_value.get("browser_download_url") or dict_value.get("url") or "").strip()
    if not name or not url.startswith("https://"):
        return None
    try:
        size = max(0, int(dict_value.get("size") or 0))
    except (TypeError, ValueError):
        size = 0
    digest = ""
    for key in ("sha256", "digest", "checksum"):
        digest = _sha(dict_value.get(key))
        if digest:
            break
    return ReleaseAsset(name=name, url=url, size=size, sha256=digest)


def parse_release(payload: Mapping, current: object, repo: str = DEFAULT_REPO) -> UpdateCheck:
    """Turn one GitHub release response into the app's small result.

    A release without a zip or without a published SHA-256 is still readable:
    it is reported as available, and the download step refuses it with a
    sentence. That keeps the check useful even on a release missing an asset.
    """
    if not isinstance(payload, Mapping):
        raise ReleaseError("release JSON is not an object")
    tag = payload.get("tag_name") or payload.get("version")
    version = parse_version(tag)
    if version is None:
        raise ReleaseError("release has no semver tag: %r" % (tag,))
    current_version = parse_version(current)
    if current_version is None:
        raise UpdateError("installed version is not semver: %r" % (current,))
    assets = []
    for item in payload.get("assets") or ():
        if isinstance(item, Mapping):
            asset = _asset(item)
            if asset is not None:
                assets.append(asset)
    zips = [item for item in assets if item.name.lower().endswith(".zip")]
    # A source snapshot can never update an installed program; GitHub also
    # exposes one outside `assets`, but a release that uploads it as a file
    # must not win over the Windows build.
    zips = [
        item
        for item in zips
        if "source" not in item.name.lower() and not item.name.lower().startswith("vanta-source")
    ]
    # Prefer the Windows build when a release also ships other zips.
    zips.sort(
        key=lambda item: (
            0 if "windows" in item.name.lower() or "win" in item.name.lower() else 1,
            item.name.lower(),
        )
    )
    # Newer releases ship the one-file exe only (VANTA.exe + SHA256SUMS.txt).
    # The exe is accepted when there is no zip; the zip keeps priority when
    # both exist so an older release updates the same way it always did.
    exes = [item for item in assets if is_exe_asset(item)]
    asset = zips[0] if zips else (exes[0] if exes else None)
    checksum_asset = None
    manifest_asset = None
    signature_asset = None
    for item in assets:
        lower = item.name.lower()
        if lower == MANIFEST_NAME:
            manifest_asset = item
            continue
        if lower == SIGNATURE_NAME:
            signature_asset = item
            continue
        if item is asset:
            continue
        if checksum_asset is None and (
            "sha256" in lower or "checksum" in lower or lower.endswith(".sha256")
        ):
            checksum_asset = item
    body = str(payload.get("body") or payload.get("changelog") or "")
    digest = _sha(payload.get("sha256")) or _sha(payload.get("digest"))
    if not digest and asset is not None:
        digest = asset.sha256 or _checksum_from_text(body, asset.name)
    if not digest and asset is not None and checksum_asset is not None:
        # The checksum file is fetched during the download, not here: the
        # check must stay fast and work without the extra request.
        pass
    changelog = body.strip()
    if len(changelog) > MAX_CHANGELOG:
        changelog = changelog[:MAX_CHANGELOG].rstrip() + "\n..."
    return UpdateCheck(
        current=str(current),
        version=str(version),
        available=compare_versions(str(version), str(current_version)) > 0,
        published=str(payload.get("published_at") or payload.get("created_at") or ""),
        changelog=changelog,
        release_url=str(payload.get("html_url") or ""),
        asset=ReleaseAsset(asset.name, asset.url, asset.size, digest)
        if asset is not None
        else None,
        checksum_asset=checksum_asset,
        manifest_asset=manifest_asset,
        signature_asset=signature_asset,
    )


def _read(response, limit: int = 2 * 1024 * 1024) -> bytes:
    """Read a response and close it even if a fake response has no context."""
    try:
        data = response.read(limit + 1)
    finally:
        close = getattr(response, "close", None)
        if close is not None:
            close()
    if len(data) > limit:
        raise ReleaseError("release response is too large")
    return data


def _request(url: str) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        },
    )


def check_for_update(
    current: object,
    *,
    repo: object = None,
    opener: Callable | None = None,
    timeout: float = REQUEST_TIMEOUT,
) -> UpdateCheck:
    """Read the latest release from a public GitHub repository.

    No token is read and no token is sent. A missing network, a 404, a rate
    limit or malformed JSON all come back as an `UpdateNetworkError` or
    `ReleaseError` with a short sentence, never a traceback.
    """
    wanted = normalise_repo(repo or os.environ.get("VANTA_UPDATE_REPO") or DEFAULT_REPO)
    opener = opener or urllib.request.urlopen
    url = RELEASE_API % wanted
    try:
        response = opener(_request(url), timeout=timeout)
        data = _read(response)
        payload = json.loads(data.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateNetworkError(
                "GitHub returned 404: the repository or its latest release "
                "does not exist (%s)" % wanted
            ) from exc
        if exc.code in (403, 429):
            raise UpdateNetworkError(
                "GitHub rate limit reached (HTTP %s); try again later" % exc.code
            ) from exc
        raise UpdateNetworkError("GitHub returned HTTP %s for %s" % (exc.code, wanted)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise UpdateNetworkError("could not reach GitHub: %s" % reason) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReleaseError("GitHub returned invalid JSON") from exc
    return parse_release(payload, current, wanted)


_MD_RULE = re.compile(r"^\s*(?:(?:[-*_]\s*){3,})$")
_MD_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
_MD_QUOTE = re.compile(r"^\s{0,3}>\s?")
_MD_BULLET = re.compile(r"^\s*[-*+]\s+")
_MD_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_MD_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_MD_CODE = re.compile(r"`([^`]+)`")
_MD_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)\*(?![\w*])")


def plain_notes(text: object) -> str:
    """Release notes as plain text for the Updates page and the console.

    GitHub release bodies arrive as markdown: heading marks, bold stars,
    backticks, links and horizontal rules. The page and the console show
    words, so the marks are dropped and the content stays: headings keep
    their words, bullets stay as `- `, links keep only their label,
    italic and bold keep the sentence, and rules and repeated blank lines
    disappear. CRLF folds to LF and anything that is not text returns ''.
    """
    if not isinstance(text, str) or not text.strip():
        return ""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for raw in cleaned.split("\n"):
        line = raw.strip()
        if _MD_RULE.match(line):
            lines.append("")
            continue
        line = _MD_QUOTE.sub("", line)
        if _MD_HEADING.match(line):
            line = _MD_HEADING.sub("", line)
        elif _MD_BULLET.match(line):
            line = _MD_BULLET.sub("- ", line)
        line = _MD_LINK.sub(r"\1", line)
        line = _MD_BOLD.sub(lambda m: m.group(1) or m.group(2) or "", line)
        line = _MD_CODE.sub(r"\1", line)
        line = _MD_ITALIC.sub(r"\1", line)
        lines.append(line.strip())
    out = []
    for line in lines:
        if line == "":
            if out and out[-1] == "":
                continue
            out.append("")
        else:
            out.append(line)
    while out and out[0] == "":
        out.pop(0)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def format_check(check: UpdateCheck, language: str = "en") -> str:
    """The console report, in the same two languages as the page."""
    spanish = str(language).lower().startswith("es")
    if check.available:
        first = "Actualización disponible: %s -> %s" if spanish else "Update available: %s -> %s"
        first = first % (check.current, check.version)
    else:
        first = (
            "VANTA %s está al día" % check.current
            if spanish
            else "VANTA %s is up to date" % check.current
        )
    lines = [first]
    if check.published:
        lines.append(("Publicada: %s" % check.date if spanish else "Published: %s" % check.date))
    if check.available and check.changelog:
        lines.append("")
        lines.append("Cambios:" if spanish else "Changes:")
        lines.append(plain_notes(check.changelog) or check.changelog)
    if check.available and check.asset is None:
        lines.append(
            "No VANTA.exe or zip asset was published."
            if not spanish
            else "La release no publica ningún VANTA.exe ni zip."
        )
    return "\n".join(lines)


def is_exe_asset(asset: ReleaseAsset) -> bool:
    """True for the one-file Windows build shipped beside SHA256SUMS.txt."""
    name = asset.name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name == "vanta.exe"


def is_binary_asset(asset: ReleaseAsset | None) -> bool:
    """An exe asset is staged as VANTA.exe, not extracted from a zip."""
    return asset is not None and is_exe_asset(asset)


def _requires_signature(version: object) -> bool:
    """Releases from 0.8.0 on must carry a signed manifest."""
    parsed = parse_version(version)
    if parsed is None:
        return True
    return compare_versions(str(parsed), SIGNED_FROM) >= 0


def _fetch_bytes(
    url: str,
    opener: Callable | None,
    timeout: float,
    limit: int,
    what: str,
) -> bytes:
    opener = opener or urllib.request.urlopen
    try:
        response = opener(_request(url), timeout=timeout)
        return _read(response, limit)
    except urllib.error.HTTPError as exc:
        raise UpdateNetworkError(
            "could not download the %s: HTTP %s" % (what, exc.code)
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise UpdateNetworkError("could not download the %s: %s" % (what, reason)) from exc


def verify_manifest(
    check: UpdateCheck,
    *,
    opener: Callable | None = None,
    timeout: float = REQUEST_TIMEOUT,
    public_key: str | None = None,
) -> tuple[str, int]:
    """Check the signed manifest and return (sha256, size) for the asset.

    The manifest bytes are signed with Ed25519. The key is pinned in the
    app, so a changed release on GitHub cannot pass without the private key.
    Every failure raises SignatureError: nothing is downloaded on a guess.
    """
    key_text = RELEASE_PUBLIC_KEY if public_key is None else str(public_key or "")
    key = ed25519.public_from_hex(key_text)
    if key is None:
        raise SignatureError("no valid release public key is pinned")
    if check.asset is None:
        raise ReleaseError("the release has no VANTA.exe or zip asset")
    if check.manifest_asset is None or check.signature_asset is None:
        raise SignatureError("the release is not signed")
    manifest_bytes = _fetch_bytes(
        check.manifest_asset.url, opener, timeout, MANIFEST_LIMIT, "signed manifest"
    )
    signature_text = _fetch_bytes(
        check.signature_asset.url, opener, timeout, SIGNATURE_LIMIT, "manifest signature"
    ).decode("ascii", "replace")
    signature = ed25519.signature_from_text(signature_text)
    if signature is None:
        raise SignatureError("the manifest signature is not valid hex or base64")
    if not ed25519.verify(key, manifest_bytes, signature):
        raise SignatureError("the release manifest signature is not valid")
    try:
        payload = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SignatureError("the signed manifest is not valid JSON") from exc
    if not isinstance(payload, dict) or payload.get("schema") != MANIFEST_SCHEMA:
        raise SignatureError("the signed manifest has an unknown schema")
    version = payload.get("version")
    parsed_version = parse_version(version)
    if parsed_version is None or compare_versions(str(parsed_version), check.version) != 0:
        raise SignatureError("the signed manifest is for another version")
    tag = payload.get("tag")
    if tag is not None:
        parsed_tag = parse_version(tag)
        if parsed_tag is None or parsed_tag != parsed_version:
            raise SignatureError("the signed manifest tag does not match its version")
    entries = payload.get("assets")
    if not isinstance(entries, list):
        raise SignatureError("the signed manifest has no asset list")
    wanted = check.asset.name
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("name") != wanted:
            continue
        digest = _sha(entry.get("sha256"))
        if not digest:
            raise SignatureError("the signed manifest has no valid SHA-256 for %s" % wanted)
        try:
            size = int(entry.get("size") or 0)
        except (TypeError, ValueError):
            raise SignatureError(
                "the signed manifest has an invalid size for %s" % wanted
            ) from None
        if size < 0:
            raise SignatureError("the signed manifest has an invalid size for %s" % wanted)
        if check.asset.sha256 and check.asset.sha256 != digest:
            raise SignatureError("the release digest does not match the signed manifest")
        return digest, size
    raise SignatureError("the signed manifest does not list %s" % wanted)


def _expected_asset(
    check: UpdateCheck,
    *,
    opener: Callable | None = None,
    timeout: float = REQUEST_TIMEOUT,
    public_key: str | None = None,
) -> tuple[str, int]:
    """The SHA-256 and size the release publishes for its asset, or raise."""
    if check.asset is None:
        raise ReleaseError("the release has no VANTA.exe or zip asset")
    if check.manifest_asset is not None or check.signature_asset is not None:
        return verify_manifest(check, opener=opener, timeout=timeout, public_key=public_key)
    if _requires_signature(check.version):
        raise SignatureError("the release is not signed")
    if check.asset.sha256:
        return check.asset.sha256, 0
    if check.checksum_asset is not None:
        text = _fetch_bytes(
            check.checksum_asset.url, opener, timeout, 1024 * 1024, "SHA-256 file"
        ).decode("utf-8", "replace")
        digest = _checksum_from_text(text, check.asset.name)
        if digest:
            return digest, 0
    raise ReleaseError("the release does not publish a SHA-256 for %s" % check.asset.name)


def expected_sha256(
    check: UpdateCheck,
    *,
    opener: Callable | None = None,
    timeout: float = REQUEST_TIMEOUT,
    public_key: str | None = None,
) -> str:
    """The hash the release publishes for its exe or zip, or raise."""
    return _expected_asset(check, opener=opener, timeout=timeout, public_key=public_key)[0]


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _payload_name(check: UpdateCheck) -> str:
    if check.asset is None:
        raise ReleaseError("the release has no VANTA.exe or zip asset")
    if is_binary_asset(check.asset):
        return "VANTA.exe"
    name = os.path.basename(check.asset.name.replace("\\", "/"))
    if not name or name in (".", ".."):
        raise ReleaseError("the release zip has no usable file name")
    return name


def _copy_response(
    response,
    path: str,
    total_hint: int = 0,
    progress: Callable[[int, int], None] | None = None,
    *,
    mode: str = "wb",
    offset: int = 0,
) -> int:
    """Write one response to `path`; `mode="ab"` continues a partial file."""
    total = total_hint
    header = getattr(response, "headers", None)
    if header is not None:
        try:
            length = int(header.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length:
            total = max(total, offset + length)
    done = offset
    try:
        with open(path, mode) as out:
            while True:
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
    finally:
        close = getattr(response, "close", None)
        if close is not None:
            close()
    if progress is not None:
        progress(done, total or done)
    return done


def _resume_request(url: str, offset: int) -> urllib.request.Request:
    request = _request(url)
    if offset > 0:
        request.add_header("Range", "bytes=%d-" % offset)
    return request


def _download_asset(
    asset: ReleaseAsset,
    archive: str,
    opener: Callable,
    timeout: float,
    progress: Callable[[int, int], None] | None,
    *,
    attempts: int = DOWNLOAD_ATTEMPTS,
    delay: float = RETRY_DELAY,
) -> None:
    """Download `asset` to `archive` with retries and Range resume.

    The partial file is `archive + ".part"`. A 206 answer appends to it; a
    200 answer (the server ignored the Range header) starts again from zero.
    A response shorter than its Content-Length is treated as a dropped line
    and resumed, not trusted. Only after a complete body is the `.part`
    file renamed to `archive`.
    """
    part = archive + ".part"
    last: UpdateNetworkError | None = None
    tries = max(1, attempts)
    for attempt in range(tries):
        offset = os.path.getsize(part) if os.path.isfile(part) else 0
        try:
            response = opener(_resume_request(asset.url, offset), timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and offset:
                try:
                    os.remove(part)
                except OSError:
                    pass
                last = UpdateNetworkError(
                    "could not download the update: HTTP %s" % exc.code
                )
                continue
            last = UpdateNetworkError("could not download the update: HTTP %s" % exc.code)
            if 400 <= exc.code < 500 and exc.code not in (408, 429):
                raise last from exc
            if attempt + 1 < tries and delay > 0:
                time.sleep(delay * (attempt + 1))
            continue
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            last = UpdateNetworkError("could not download the update: %s" % reason)
            if attempt + 1 < tries and delay > 0:
                time.sleep(delay * (attempt + 1))
            continue
        status = getattr(response, "status", None)
        if status is None:
            status = getattr(response, "code", None)
        mode = "ab" if offset and status == 206 else "wb"
        base = offset if mode == "ab" else 0
        header = getattr(response, "headers", None)
        expected = 0
        if header is not None:
            try:
                expected = int(header.get("Content-Length") or 0)
            except (TypeError, ValueError):
                expected = 0
        try:
            written = _copy_response(
                response, part, asset.size, progress, mode=mode, offset=base
            ) - base
        except (OSError, TimeoutError) as exc:
            last = UpdateNetworkError("could not download the update: %s" % exc)
            if attempt + 1 < tries and delay > 0:
                time.sleep(delay * (attempt + 1))
            continue
        if expected and written < expected:
            last = UpdateNetworkError(
                "the download stopped at %d of %d bytes" % (base + written, base + expected)
            )
            if attempt + 1 < tries and delay > 0:
                time.sleep(delay * (attempt + 1))
            continue
        try:
            os.replace(part, archive)
        except OSError as exc:
            raise UpdateNetworkError("could not save the update: %s" % exc) from exc
        return
    if last is not None:
        raise last
    raise UpdateNetworkError("could not download the update")


def extract_zip(archive: str, destination: str) -> str:
    """Extract a zip without allowing `..`, absolute paths or symlinks."""
    root = os.path.abspath(destination)
    if not os.path.isdir(root):
        os.makedirs(root, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        bad = bundle.testzip()
        if bad is not None:
            raise ReleaseError("the update zip is damaged at %s" % bad)
        for info in bundle.infolist():
            raw = info.filename.replace("\\", "/")
            parts = PurePosixPath(raw).parts
            if not parts or raw.startswith("/") or ".." in parts or (parts and ":" in parts[0]):
                raise ReleaseError("the update zip contains an unsafe path: %s" % info.filename)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ReleaseError("the update zip contains a symlink: %s" % info.filename)
            target = os.path.abspath(os.path.join(root, *parts))
            if os.path.commonpath((root, target)) != root:
                raise ReleaseError("the update zip escapes its folder: %s" % info.filename)
            if info.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with bundle.open(info) as source, open(target, "wb") as out:
                shutil.copyfileobj(source, out, CHUNK)
    return payload_root(root)


def payload_root(folder: str) -> str:
    """The folder that holds the program, skipping a single wrapper dir."""
    try:
        entries = [item for item in os.listdir(folder) if item not in ("__MACOSX", ".DS_Store")]
    except OSError:
        return folder
    visible = [item for item in entries if not item.startswith(".")]
    if len(visible) == 1:
        only = os.path.join(folder, visible[0])
        if os.path.isdir(only):
            return only
    return folder


def download_update(
    check: UpdateCheck,
    *,
    opener: Callable | None = None,
    timeout: float = DOWNLOAD_TIMEOUT,
    progress: Callable[[int, int], None] | None = None,
    temp_dir: str | None = None,
    public_key: str | None = None,
) -> Downloaded:
    """Verify the release, download, hash and only then unpack one asset.

    The signed manifest is checked before the big file is fetched, so an
    unsigned or changed release costs no download. A zip is extracted; a
    one-file VANTA.exe is copied into the payload folder under its own name,
    so staging and the restart swap find it the same way. A missing, wrong
    size or different SHA-256 throws the download away. The folder is for
    staging only; nothing in it is executed.
    """
    if check.asset is None:
        raise ReleaseError("the release has no VANTA.exe or zip asset")
    opener = opener or urllib.request.urlopen
    expected, expected_size = _expected_asset(
        check, opener=opener, timeout=timeout, public_key=public_key
    )
    folder = tempfile.mkdtemp(prefix="vanta-update-", dir=temp_dir)
    archive = os.path.join(folder, _payload_name(check))
    extracted = os.path.join(folder, "payload")
    try:
        _download_asset(check.asset, archive, opener, timeout, progress)
        actual_size = os.path.getsize(archive)
        if expected_size and actual_size != expected_size:
            raise ChecksumError(
                "size does not match: expected %d, got %d" % (expected_size, actual_size)
            )
        actual = sha256_file(archive)
        if actual != expected:
            raise ChecksumError("SHA-256 does not match: expected %s, got %s" % (expected, actual))
        if is_binary_asset(check.asset):
            os.makedirs(extracted, exist_ok=True)
            root = extracted
            shutil.copyfile(archive, os.path.join(root, "VANTA.exe"))
        else:
            root = extract_zip(archive, extracted)
        return Downloaded(check=check, archive=archive, root=root, sha256=actual, temp_dir=folder)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def _data_dir(value: str | None = None) -> str:
    if value:
        return os.path.abspath(value)
    from .resources import app_data_dir

    return app_data_dir()


def install_root() -> str:
    """Where the program itself lives, apart from the data folder."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def update_dir(data_dir: str | None = None) -> str:
    path = os.path.join(_data_dir(data_dir), "updates")
    os.makedirs(path, exist_ok=True)
    return path


def _asset_payload(asset: ReleaseAsset | None) -> dict | None:
    if asset is None:
        return None
    return {
        "name": asset.name,
        "url": asset.url,
        "size": int(asset.size or 0),
        "sha256": asset.sha256,
    }


def _asset_from(value: object) -> ReleaseAsset | None:
    """A cached asset is only trusted when its URL is the published HTTPS one."""
    if not isinstance(value, dict):
        return None
    name = value.get("name")
    url = value.get("url")
    if not isinstance(name, str) or not name:
        return None
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    try:
        size = max(0, int(value.get("size") or 0))
    except (TypeError, ValueError):
        return None
    return ReleaseAsset(name=name, url=url, size=size, sha256=_sha(value.get("sha256")))


def read_cached_check(
    current: object,
    *,
    repo: object = DEFAULT_REPO,
    data_dir: str | None = None,
    max_age: float = CACHE_MAX_AGE,
    now: float | None = None,
) -> UpdateCheck | None:
    """The last GitHub answer, when it is this repo's and younger than six hours.

    A missing, corrupt, stale or foreign cache returns None. The caller then
    asks GitHub or leaves the page in its resting state; no stale number is
    painted as the latest release.
    """
    try:
        wanted = normalise_repo(repo or DEFAULT_REPO)
        path = os.path.join(update_dir(data_dir), CACHE_FILE)
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, UpdateError):
        return None
    if not isinstance(payload, dict) or payload.get("schema") != CACHE_SCHEMA:
        return None
    if payload.get("repo") != wanted:
        return None
    try:
        checked_at = float(payload.get("checked_at"))
        stamp = time.time() if now is None else float(now)
    except (TypeError, ValueError):
        return None
    age = stamp - checked_at
    if age < 0 or age > max_age:
        return None
    version = payload.get("version")
    if not isinstance(version, str) or not version:
        return None
    try:
        available = compare_versions(version, current) > 0
    except UpdateError:
        return None

    def text(key: str) -> str:
        value = payload.get(key)
        return value if isinstance(value, str) else ""

    release_url = text("release_url")
    if release_url and not release_url.startswith("https://"):
        release_url = ""
    return UpdateCheck(
        current=str(current),
        version=version,
        available=available,
        published=text("published"),
        changelog=text("changelog")[:MAX_CHANGELOG],
        release_url=release_url,
        asset=_asset_from(payload.get("asset")),
        checksum_asset=_asset_from(payload.get("checksum_asset")),
        manifest_asset=_asset_from(payload.get("manifest_asset")),
        signature_asset=_asset_from(payload.get("signature_asset")),
    )


def write_cached_check(
    check: UpdateCheck,
    *,
    repo: object = DEFAULT_REPO,
    data_dir: str | None = None,
    now: float | None = None,
) -> bool:
    """Write the last answer atomically. A read-only disk is not an error."""
    try:
        wanted = normalise_repo(repo or DEFAULT_REPO)
        payload = {
            "schema": CACHE_SCHEMA,
            "repo": wanted,
            "checked_at": time.time() if now is None else float(now),
            "version": check.version,
            "published": check.published,
            "changelog": check.changelog,
            "release_url": check.release_url,
            "asset": _asset_payload(check.asset),
            "checksum_asset": _asset_payload(check.checksum_asset),
            "manifest_asset": _asset_payload(check.manifest_asset),
            "signature_asset": _asset_payload(check.signature_asset),
        }
        folder = update_dir(data_dir)
        fd, temp = tempfile.mkstemp(prefix=".latest-", suffix=".tmp", dir=folder)
    except (OSError, TypeError, ValueError, UpdateError):
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
        os.replace(temp, os.path.join(folder, CACHE_FILE))
        return True
    except (OSError, TypeError, ValueError):
        return False
    finally:
        try:
            os.unlink(temp)
        except OSError:
            pass


def pending_update(data_dir: str | None = None) -> dict | None:
    """The manifest of a staged update, if one exists and its files do."""
    folder = os.path.join(update_dir(data_dir), "pending")
    manifest = os.path.join(folder, "pending.json")
    if not os.path.isfile(manifest):
        return None
    try:
        with open(manifest, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or not payload.get("version"):
        return None
    if parse_version(payload.get("version")) is None:
        return None
    if not os.path.isdir(os.path.join(folder, "payload")):
        return None
    payload["folder"] = folder
    return payload


def exe_looks_valid(path: str) -> bool:
    """A real program starts with `MZ`; an empty or truncated copy does not."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < 1024:
            return False
        with open(path, "rb") as handle:
            return handle.read(2) == b"MZ"
    except OSError:
        return False


def log_update(message: str, data_dir: str | None = None) -> None:
    """One line in the same apply log the helper and the launcher write."""
    try:
        with open(os.path.join(update_dir(data_dir), "apply.log"), "a", encoding="utf-8") as handle:
            handle.write("%s update: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except OSError:
        pass


def installed_version(data_dir: str | None = None) -> str:
    """The version the last successful apply left on disk.

    A staged download is not proof of what is installed: it can outlive the
    build that staged it. This marker is the launcher's forward-only rule.
    """
    path = os.path.join(update_dir(data_dir), "installed.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, TypeError):
        return ""
    version = str(payload.get("version") or "")
    return version if parse_version(version) is not None else ""


def mark_installed(version: object, *, exe_sha256: str = "", data_dir: str | None = None) -> bool:
    """Record the version and hash that now run from the install folder."""
    text = str(version or "")
    if parse_version(text) is None:
        return False
    path = os.path.join(update_dir(data_dir), "installed.json")
    temporary = path + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(
                {"version": text, "exe_sha256": exe_sha256, "at": time.time()},
                handle,
                ensure_ascii=False,
            )
        os.replace(temporary, path)
        return True
    except OSError as exc:
        log_update("could not record the installed version: %s" % exc, data_dir)
        return False


def trial_update(data_dir: str | None = None) -> dict | None:
    """The marker of a new version that has not proved a clean start yet."""
    path = os.path.join(update_dir(data_dir), TRIAL_FILE)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    version = payload.get("version")
    if not isinstance(version, str) or parse_version(version) is None:
        return None
    return payload


def mark_trial(version: object, *, exe_sha256: str = "", data_dir: str | None = None) -> bool:
    """Keep the old exe until the new version opens and closes cleanly."""
    text = str(version or "")
    if parse_version(text) is None:
        return False
    path = os.path.join(update_dir(data_dir), TRIAL_FILE)
    temporary = path + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(
                {"version": text, "exe_sha256": str(exe_sha256 or ""), "at": time.time()},
                handle,
                ensure_ascii=False,
            )
        os.replace(temporary, path)
        return True
    except OSError as exc:
        log_update("could not record the trial start: %s" % exc, data_dir)
        return False


def clear_trial(
    data_dir: str | None = None, *, target: str | None = None, remove_old: bool = True
) -> None:
    """Drop the trial marker and, when asked, the old exe beside the app."""
    try:
        os.remove(os.path.join(update_dir(data_dir), TRIAL_FILE))
    except OSError:
        pass
    if remove_old and target:
        try:
            os.remove(os.path.join(os.path.abspath(target), "VANTA.exe.old"))
        except OSError:
            pass


def stage_update(
    downloaded: Downloaded, *, data_dir: str | None = None, target: str | None = None
) -> dict:
    """Keep a verified extraction for the next start of the app."""
    root = _data_dir(data_dir)
    updates = update_dir(root)
    if not installed_version(root) and downloaded.check.current:
        mark_installed(downloaded.check.current, data_dir=root)
    pending = os.path.join(updates, "pending")
    old = os.path.join(updates, "pending-old")
    if os.path.isdir(old):
        shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(pending):
        os.replace(pending, old)
    try:
        os.makedirs(pending, exist_ok=True)
        shutil.copytree(downloaded.root, os.path.join(pending, "payload"), dirs_exist_ok=True)
        manifest = {
            "version": downloaded.check.version,
            "current": downloaded.check.current,
            "published": downloaded.check.published,
            "sha256": downloaded.sha256,
            "target": os.path.abspath(target or install_root()),
            "changelog": downloaded.check.changelog,
            "release_url": downloaded.check.release_url,
            "created": time.time(),
        }
        # A release is flat, but a hand-made zip may keep one top folder.
        # Hash the exe where the applier will actually find it.
        payload_root_dir = payload_root(os.path.join(pending, "payload"))
        exe = os.path.join(payload_root_dir, "VANTA.exe")
        if os.path.isfile(exe):
            manifest["exe_sha256"] = sha256_file(exe)
        launcher = os.path.join(payload_root_dir, LAUNCHER_COPY)
        if os.path.isfile(launcher):
            manifest["launcher_sha256"] = sha256_file(launcher)
        with open(os.path.join(pending, "pending.json"), "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
    except Exception:
        shutil.rmtree(pending, ignore_errors=True)
        if os.path.isdir(old):
            os.replace(old, pending)
        raise
    shutil.rmtree(old, ignore_errors=True)
    return manifest


def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath(
            (os.path.abspath(path), os.path.abspath(folder))
        ) == os.path.abspath(folder)
    except ValueError:
        return False


def apply_extracted(
    source: str,
    target: str,
    *,
    data_dir: str | None = None,
    expected: Mapping[str, str] | None = None,
) -> list[str]:
    """Copy the program files over `target` without deleting any file.

    User data lives in `data_dir`; a destination inside it is never written.
    The update is copied through a temporary name and then replaced, so a
    locked file leaves the old one in place instead of a half-written exe.
    Every copy is hashed before it replaces anything, and `expected` pins
    the files whose SHA-256 the manifest already named. Existing program
    files are backed up first; a failure in a later replace restores every
    file already changed, so a mixed install is not left behind.
    """
    root = payload_root(source)
    destination = os.path.abspath(target)
    data = os.path.abspath(data_dir) if data_dir else ""
    os.makedirs(destination, exist_ok=True)
    backup = tempfile.mkdtemp(prefix="vanta-rollback-")
    pending = []
    copied = []
    try:
        for current, dirs, files in os.walk(root):
            dirs[:] = [item for item in dirs if item != "__MACOSX"]
            for name in sorted(files):
                source_path = os.path.join(current, name)
                relative = os.path.relpath(source_path, root)
                if os.path.islink(source_path):
                    continue
                if relative.split(os.sep, 1)[0].lower() in PROTECTED_TOP:
                    continue
                if data and _inside(os.path.join(destination, relative), data):
                    continue
                target_path = os.path.abspath(os.path.join(destination, relative))
                if os.path.commonpath((destination, target_path)) != destination:
                    raise ReleaseError("update file escapes the install folder: %s" % relative)
                key = relative.replace(os.sep, "/")
                source_hash = sha256_file(source_path)
                if expected and key in expected and source_hash != expected[key]:
                    raise ReleaseError("the update file does not match its SHA-256: %s" % key)
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                backup_path = os.path.join(backup, relative)
                if os.path.exists(target_path):
                    os.makedirs(os.path.dirname(backup_path), exist_ok=True)
                    shutil.copy2(target_path, backup_path)
                temporary = target_path + ".vanta-new"
                shutil.copy2(source_path, temporary)
                if sha256_file(temporary) != source_hash:
                    raise UpdateError("the copied file does not match its source: %s" % key)
                pending.append((temporary, target_path, backup_path))
        for temporary, target_path, _backup in pending:
            os.replace(temporary, target_path)
            copied.append(os.path.relpath(target_path, destination))
    except Exception as exc:
        for temporary, _target, _backup in pending:
            try:
                if os.path.exists(temporary):
                    os.remove(temporary)
            except OSError:
                pass
        for relative in copied:
            target_path = os.path.join(destination, relative)
            backup_path = os.path.join(backup, relative)
            try:
                if os.path.exists(backup_path):
                    shutil.copy2(backup_path, target_path)
                elif os.path.exists(target_path):
                    os.remove(target_path)
            except OSError:
                pass
        if isinstance(exc, (ReleaseError, UpdateError)):
            raise
        raise UpdateError("could not replace %s: %s" % (destination, exc)) from exc
    finally:
        shutil.rmtree(backup, ignore_errors=True)
    return copied


def apply_pending_update(
    *,
    data_dir: str | None = None,
    target: str | None = None,
    guard: Callable[[], bool] | None = None,
    installed: object = None,
) -> ApplyResult | None:
    """Apply a staged update at startup, never beside a live session.

    A pending zip is only useful when it is newer than the version it was
    staged from. An old manifest left over from a previous install must not
    turn a newer VANTA into an older one; it is discarded without touching
    the install. `installed` lets the helper compare against the version it
    is actually running when that is newer than the manifest's origin.
    """
    payload = pending_update(data_dir)
    if payload is None:
        return None
    base = installed if installed is not None else payload.get("current")
    if base is not None:
        try:
            newer = compare_versions(payload["version"], base) > 0
        except UpdateError:
            newer = False
        if not newer:
            clear_pending(data_dir)
            return None
    if guard is not None and guard():
        raise UpdateBlocked("a session is running or the bot is armed")
    from .session_lock import active_session, update_guard

    room = _data_dir(data_dir)
    try:
        with update_guard(room):
            if active_session(room) is not None:
                raise UpdateBlocked("a session is running or the bot is armed")
            folder = payload["folder"]
            destination = os.path.abspath(target or payload.get("target") or install_root())
            payload_dir = os.path.join(folder, "payload")
            # A payload that cannot replace the program would close the app
            # and leave the same version behind. Refuse it now, with the
            # staged files still in place for a later, correct download.
            if os.path.isfile(os.path.join(destination, "VANTA.exe")) and not os.path.isfile(
                os.path.join(payload_root(payload_dir), "VANTA.exe")
            ):
                raise UpdateError("the update payload has no VANTA.exe for this install")
            expected = str(payload.get("exe_sha256") or "")
            payload_exe = os.path.join(payload_root(payload_dir), "VANTA.exe")
            if expected and os.path.isfile(payload_exe) and sha256_file(payload_exe) != expected:
                raise ReleaseError("the staged VANTA.exe does not match its SHA-256")
            expected_files = {}
            if expected and os.path.isfile(payload_exe):
                expected_files["VANTA.exe"] = expected
            copied = apply_extracted(payload_dir, destination, data_dir=room, expected=expected_files)
            installed = os.path.join(destination, "VANTA.exe")
            if expected and os.path.isfile(installed) and sha256_file(installed) != expected:
                raise UpdateError("the installed VANTA.exe does not match its SHA-256")
            mark_installed(str(payload["version"]), exe_sha256=expected, data_dir=room)
            result = ApplyResult(
                version=str(payload["version"]), target=destination, copied=tuple(copied)
            )
            shutil.rmtree(folder, ignore_errors=True)
            return result
    except TimeoutError as exc:
        raise UpdateBlocked("another update is already being applied") from exc
    except OSError as exc:
        raise UpdateError("could not reserve the update step: %s" % exc) from exc


def _swap_log(message: str, data_dir: str | None = None) -> None:
    """One line in the same apply log the helper writes."""
    log_update("swap: %s" % message, data_dir)


def _swap_error(exc: BaseException) -> str:
    parts = [str(exc) or type(exc).__name__]
    winerror = getattr(exc, "winerror", None)
    if winerror is not None:
        parts.append("winerror=%s" % winerror)
    return " | ".join(parts)


def _swap_names(target: str) -> tuple[str, str, str]:
    exe = os.path.join(os.path.abspath(target), "VANTA.exe")
    return exe, exe + ".old", exe + ".new"


def _retry_io(
    action,
    *,
    data_dir: str | None = None,
    what: str = "file",
    attempts: int = 4,
    base: float = 0.05,
):
    """Run one file operation again when Windows says it is busy.

    Antivirus scanners and the indexer hold short locks after a write. Only
    those transient codes are retried; a real permission error is reported.
    """
    last: OSError | None = None
    for attempt in range(attempts):
        try:
            return action()
        except OSError as exc:
            last = exc
            winerror = getattr(exc, "winerror", None)
            transient = winerror in RETRY_WINERRORS or exc.errno in (
                errno.EACCES,
                errno.EBUSY,
                errno.EPERM,
            )
            if not transient or attempt == attempts - 1:
                raise
            delay = base * (2**attempt)
            log_update("retrying %s in %.2fs: %s" % (what, delay, exc), data_dir)
            time.sleep(delay)
    if last is not None:
        raise last
    raise UpdateError("could not %s" % what)


def install_launcher(target: str | None = None, *, data_dir: str | None = None) -> str:
    """Put the stable launcher back if it is missing.

    The root launcher is never part of an update, but a release carries a
    second copy under `launcher/`. That copy is only a repair source; the
    running launcher stays where it is.
    """
    root = os.path.abspath(target or install_root())
    destination = os.path.join(root, LAUNCHER_NAME)
    if exe_looks_valid(destination):
        return ""
    candidates: list[tuple[str, str]] = []
    local = os.path.join(root, LAUNCHER_COPY)
    if exe_looks_valid(local):
        candidates.append((local, ""))
    payload = pending_update(data_dir)
    if payload is not None:
        payload_root_dir = payload_root(os.path.join(payload["folder"], "payload"))
        expected = str(payload.get("launcher_sha256") or "")
        for path in (
            os.path.join(payload_root_dir, LAUNCHER_COPY),
            os.path.join(payload_root_dir, LAUNCHER_NAME),
        ):
            if exe_looks_valid(path):
                candidates.append((path, expected))
    for source, expected in candidates:
        if expected and sha256_file(source) != expected:
            log_update("ignored a launcher copy with a wrong SHA-256: %s" % source, data_dir)
            continue
        temporary = destination + ".repair"
        try:
            _retry_io(
                lambda source=source, temporary=temporary: shutil.copy2(source, temporary),
                data_dir=data_dir,
                what="copy the launcher",
            )
            if not exe_looks_valid(temporary):
                raise UpdateError("the launcher copy is not a program")
            _retry_io(
                lambda temporary=temporary, destination=destination: os.replace(
                    temporary, destination
                ),
                data_dir=data_dir,
                what="replace the launcher",
            )
            if not exe_looks_valid(destination):
                raise UpdateError("the restored launcher is not a program")
            log_update("restored %s from %s" % (LAUNCHER_NAME, source), data_dir)
            return "restored %s" % LAUNCHER_NAME
        except (OSError, UpdateError) as exc:
            try:
                if os.path.exists(temporary):
                    os.remove(temporary)
            except OSError:
                pass
            log_update("could not restore %s: %s" % (LAUNCHER_NAME, exc), data_dir)
    return ""


def _install_exe(source: str, exe: str, expected: str = "", *, data_dir: str | None = None) -> None:
    """Copy one candidate to `VANTA.exe`, verify it, and only then trust it."""
    temporary = exe + ".repair"
    try:
        _retry_io(lambda: shutil.copy2(source, temporary), data_dir=data_dir, what="copy VANTA.exe")
        if not exe_looks_valid(temporary):
            raise UpdateError("the candidate is not a Windows program")
        if expected and sha256_file(temporary) != expected:
            raise UpdateError("the candidate does not match the staged SHA-256")
        if os.path.isfile(exe):
            try:
                os.replace(exe, exe + ".bad")
            except OSError:
                pass
        _retry_io(lambda: os.replace(temporary, exe), data_dir=data_dir, what="replace VANTA.exe")
        if not exe_looks_valid(exe):
            raise UpdateError("the installed VANTA.exe is not a program")
        if expected and sha256_file(exe) != expected:
            raise UpdateError("the installed VANTA.exe does not match its SHA-256")
    finally:
        try:
            if os.path.exists(temporary):
                os.remove(temporary)
        except OSError:
            pass


def repair_install(target: str | None = None, *, data_dir: str | None = None) -> RepairResult:
    """Finish a half-applied install without asking the user anything.

    Only an incomplete state is touched: a missing or invalid `VANTA.exe`, a
    leftover `.old`/`.new`, a pending payload, or a missing launcher. A
    healthy install is left exactly as it is. The staged payload is checked
    against the SHA-256 from its manifest before it can replace the program.
    """
    root = os.path.abspath(target or install_root())
    exe, old, new = _swap_names(root)
    app_ok = exe_looks_valid(exe)
    launcher_ok = exe_looks_valid(os.path.join(root, LAUNCHER_NAME))
    pending = None
    launcher = ""
    if not app_ok or not launcher_ok:
        pending = pending_update(data_dir)
        if not launcher_ok:
            launcher = install_launcher(root, data_dir=data_dir)
    if app_ok:
        cleaned = (
            cleanup_swap(root, data_dir=data_dir)
            if (os.path.isfile(old) or os.path.isfile(new))
            else []
        )
        action = "; ".join(["healthy"] + cleaned + ([launcher] if launcher else []))
        return RepairResult(True, root, exe, action)
    if pending is not None:
        baseline = installed_version(data_dir) or str(pending.get("current") or "")
        try:
            newer = not baseline or compare_versions(pending["version"], baseline) > 0
        except UpdateError:
            newer = False
        if not newer:
            log_update(
                "discarded a staged update that is not newer: %s" % pending.get("version"), data_dir
            )
            clear_pending(data_dir)
            pending = None
    candidates: list[tuple[str, str, str]] = []
    if pending is not None:
        source = os.path.join(payload_root(os.path.join(pending["folder"], "payload")), "VANTA.exe")
        candidates.append(
            (
                source,
                str(pending.get("exe_sha256") or ""),
                "installed " + str(pending.get("version")),
            )
        )
    expected = str(pending.get("exe_sha256") or "") if pending else ""
    # A `.new` is only trusted with the hash from the manifest that produced
    # it. Without that hash it may be a copy that a crash left half-written.
    if pending is not None and expected:
        candidates.append((new, expected, "used VANTA.exe.new"))
    candidates.append((old, "", "restored VANTA.exe.old"))
    errors = []
    for source, digest, label in candidates:
        if not exe_looks_valid(source):
            continue
        if digest and sha256_file(source) != digest:
            errors.append("%s has a wrong SHA-256" % os.path.basename(source))
            log_update(errors[-1], data_dir)
            continue
        try:
            _install_exe(source, exe, digest, data_dir=data_dir)
        except (OSError, UpdateError) as exc:
            errors.append("%s: %s" % (os.path.basename(source), exc))
            log_update("could not use %s: %s" % (source, exc), data_dir)
            continue
        if pending is not None and source != old and digest:
            mark_installed(str(pending["version"]), exe_sha256=digest, data_dir=data_dir)
        if source == new:
            try:
                os.remove(new)
            except OSError:
                pass
        elif pending is not None and source.startswith(pending["folder"]):
            clear_pending(data_dir)
        if os.path.isfile(exe + ".bad"):
            try:
                os.remove(exe + ".bad")
            except OSError:
                pass
        action = "; ".join([label] + ([launcher] if launcher else []))
        log_update("repaired %s: %s" % (root, action), data_dir)
        return RepairResult(True, root, exe, action)
    error = "; ".join(errors) or "no usable VANTA.exe was found"
    log_update("could not repair %s: %s" % (root, error), data_dir)
    return RepairResult(False, root, exe, "failed", error)


def mark_pending(
    *, approved: bool | None = None, relaunch: bool | None = None, data_dir: str | None = None
) -> bool:
    """Write the launcher's instructions into the staged manifest.

    Only an approved update is applied when the app closes; a downloaded zip
    in notify mode stays staged until the user asks for it.
    """
    payload = pending_update(data_dir)
    if payload is None:
        return False
    manifest = os.path.join(payload["folder"], "pending.json")
    try:
        with open(manifest, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            return False
        if approved is not None:
            data["approved"] = bool(approved)
        if relaunch is not None:
            data["relaunch"] = bool(relaunch)
        temporary = manifest + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(temporary, manifest)
    except (OSError, ValueError) as exc:
        log_update("could not mark the staged update: %s" % exc, data_dir)
        return False
    return True


def cleanup_swap(target: str | None = None, *, data_dir: str | None = None) -> list[str]:
    """Finish or undo a swap left by an earlier start.

    A crash between the rename and the replacement can leave no `VANTA.exe`
    beside `VANTA.exe.old`. The next start restores the old executable first;
    only then does it drop the leftovers. A `.new` file is never trusted.
    """
    target = os.path.abspath(target or install_root())
    exe, old, new = _swap_names(target)
    done = []
    if not os.path.isfile(exe) and os.path.isfile(old):
        try:
            os.replace(old, exe)
            done.append("restored VANTA.exe from VANTA.exe.old")
        except OSError as exc:
            done.append("could not restore VANTA.exe: %s" % _swap_error(exc))
    if os.path.isfile(exe) and os.path.isfile(old):
        if trial_update(data_dir) is not None:
            done.append("kept VANTA.exe.old for the trial start")
        else:
            try:
                os.remove(old)
                done.append("removed VANTA.exe.old")
            except OSError as exc:
                done.append("VANTA.exe.old left for the next start: %s" % _swap_error(exc))
    if os.path.isfile(new):
        try:
            os.remove(new)
            done.append("removed VANTA.exe.new")
        except OSError as exc:
            done.append("VANTA.exe.new left for the next start: %s" % _swap_error(exc))
    for line in done:
        _swap_log(line, data_dir)
    return done


def swap_in_place(
    payload_folder: str,
    target: str | None = None,
    *,
    data_dir: str | None = None,
    clear: bool = True,
    expected_sha256: str = "",
    version: str = "",
) -> SwapResult:
    """Replace a running one-file app without a helper process.

    Windows lets the running image be renamed inside its volume, and one-file
    builds keep their libraries in `%TEMP%`, so the executable is the only
    locked program file. The new copy is written beside it as `.new` first,
    then the old name is moved aside and the new one takes its place. A
    failure in the second step restores the old name. The staged folder is
    only removed after the swap succeeded.

    The small gap between the two renames is unavoidable without a launcher;
    `cleanup_swap` restores `.old` on the next start if the process died there.
    """
    destination = os.path.abspath(target or install_root())
    exe, old, new = _swap_names(destination)
    payload = payload_root(payload_folder)
    source = os.path.join(payload, "VANTA.exe")
    if not os.path.isfile(source):
        return SwapResult(False, destination, exe, "the staged update has no VANTA.exe")
    expected = _sha(expected_sha256)
    if expected_sha256 and not expected:
        return SwapResult(False, destination, exe, "the staged SHA-256 is not valid")
    if expected and sha256_file(source) != expected:
        return SwapResult(False, destination, exe, "the staged VANTA.exe does not match its SHA-256")
    try:
        if os.path.getsize(source) <= 0:
            raise OSError("the staged VANTA.exe is empty")
        os.makedirs(destination, exist_ok=True)
        shutil.copy2(source, new)
        if os.path.getsize(new) != os.path.getsize(source):
            raise OSError("the staged VANTA.exe was copied short")
        if expected and sha256_file(new) != expected:
            raise OSError("the copied VANTA.exe does not match its SHA-256")
    except OSError as exc:
        try:
            if os.path.exists(new):
                os.remove(new)
        except OSError:
            pass
        error = "could not prepare VANTA.exe.new: %s" % _swap_error(exc)
        _swap_log(error, data_dir)
        return SwapResult(False, destination, exe, error)
    if os.path.isfile(old):
        try:
            os.remove(old)
        except OSError:
            pass
    try:
        if os.path.isfile(exe):
            os.replace(exe, old)
        os.replace(new, exe)
    except OSError as exc:
        # Put the old name back before reporting: a failed swap must leave
        # a runnable app, never a folder with only VANTA.exe.old.
        if not os.path.isfile(exe) and os.path.isfile(old):
            try:
                os.replace(old, exe)
            except OSError:
                pass
        try:
            if os.path.exists(new):
                os.remove(new)
        except OSError:
            pass
        error = "could not replace VANTA.exe: %s" % _swap_error(exc)
        _swap_log(error, data_dir)
        return SwapResult(False, destination, exe, error)
    # The program file is in place. Small release files are best effort: a
    # locked LICENSE must not undo a working executable.
    for name in sorted(os.listdir(payload)):
        source_path = os.path.join(payload, name)
        if name == "VANTA.exe" or not os.path.isfile(source_path):
            continue
        if name.lower() in ("settings.json", "learning.json", LAUNCHER_NAME.lower()):
            continue
        try:
            shutil.copy2(source_path, os.path.join(destination, name))
        except OSError as exc:
            _swap_log("kept the old %s: %s" % (name, _swap_error(exc)), data_dir)
    # The repair copy may move forward with the app; the root launcher stays.
    repair = os.path.join(payload, LAUNCHER_COPY)
    if os.path.isfile(repair):
        try:
            folder = os.path.join(destination, "launcher")
            os.makedirs(folder, exist_ok=True)
            shutil.copy2(repair, os.path.join(destination, LAUNCHER_COPY))
        except OSError as exc:
            _swap_log("kept the old launcher copy: %s" % _swap_error(exc), data_dir)
    if clear:
        clear_pending(data_dir)
    if version and parse_version(version) is not None:
        mark_installed(version, exe_sha256=expected, data_dir=data_dir)
        if os.path.isfile(old):
            mark_trial(version, exe_sha256=expected, data_dir=data_dir)
    _swap_log("replaced VANTA.exe; the next start removes VANTA.exe.old", data_dir)
    return SwapResult(True, destination, exe)


def clear_pending(data_dir: str | None = None) -> None:
    folder = os.path.join(update_dir(data_dir), "pending")
    shutil.rmtree(folder, ignore_errors=True)


def launched_by_launcher() -> bool:
    """True only when a stable launcher owns this process.

    A copied environment variable is not enough: the launcher must exist
    beside the app, or the fallback path is still the safe one.
    """
    return (
        os.environ.get(LAUNCHED_ENV) == "1"
        and bool(getattr(sys, "frozen", False))
        and os.path.isfile(os.path.join(install_root(), LAUNCHER_NAME))
    )


__all__ = [
    "ApplyResult",
    "CACHE_FILE",
    "CACHE_MAX_AGE",
    "SwapResult",
    "ChecksumError",
    "DEFAULT_REPO",
    "Downloaded",
    "EXIT_NETWORK",
    "EXIT_RELEASE",
    "EXIT_UPDATE",
    "EXIT_UP_TO_DATE",
    "EXIT_USAGE",
    "ReleaseAsset",
    "ReleaseError",
    "RELEASE_PUBLIC_KEY",
    "SemVer",
    "SIGNATURE_NAME",
    "SIGNED_FROM",
    "SignatureError",
    "MANIFEST_NAME",
    "MANIFEST_SCHEMA",
    "TRIAL_FILE",
    "UpdateBlocked",
    "UpdateCheck",
    "UpdateError",
    "UpdateNetworkError",
    "apply_extracted",
    "apply_pending_update",
    "check_for_update",
    "cleanup_swap",
    "clear_pending",
    "clear_trial",
    "compare_versions",
    "download_update",
    "expected_sha256",
    "extract_zip",
    "format_check",
    "install_launcher",
    "install_root",
    "is_newer",
    "LAUNCHED_ENV",
    "LAUNCHER_COPY",
    "LAUNCHER_NAME",
    "launched_by_launcher",
    "log_update",
    "mark_installed",
    "mark_pending",
    "mark_trial",
    "normalise_repo",
    "PROTECTED_TOP",
    "RepairResult",
    "exe_looks_valid",
    "parse_release",
    "parse_version",
    "plain_notes",
    "payload_root",
    "pending_update",
    "read_cached_check",
    "repair_install",
    "sha256_file",
    "stage_update",
    "swap_in_place",
    "trial_update",
    "update_dir",
    "verify_manifest",
    "write_cached_check",
]
