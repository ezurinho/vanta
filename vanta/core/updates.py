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

DEFAULT_REPO = "ezurinho/vanta"
RELEASE_API = "https://api.github.com/repos/%s/releases/latest"
USER_AGENT = "VANTA-updater"
REQUEST_TIMEOUT = 8
DOWNLOAD_TIMEOUT = 30
CHUNK = 64 * 1024
MAX_CHANGELOG = 6000

# User data is written under the app-data folder, not the install folder, but
# an update zip is a file from the network: never let it replace these names
# even if a release was built wrongly and put them in the archive. Bundled
# `playstyles` are program files; the user's own live in the data folder and
# are skipped by the data-dir rule below.
PROTECTED_TOP = ("settings.json", "learning.json", "profiles", "logs")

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
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$")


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
        return 1          # a release is newer than any prerelease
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
    for a, b in zip((first.major, first.minor, first.patch),
                    (second.major, second.minor, second.patch), strict=True):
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


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def normalise_repo(value: object) -> str:
    """Accept `owner/repo` or a GitHub URL; reject anything that is not one."""
    repo = str(value or "").strip()
    if repo.startswith("https://github.com/"):
        repo = repo[len("https://github.com/"):]
    elif repo.startswith("http://github.com/"):
        repo = repo[len("http://github.com/"):]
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
            r"(?:\s+\*?(.+))?$", line, re.IGNORECASE)
        if match is None:
            continue
        digest = match.group(1).lower()
        named = (match.group(2) or "").strip()
        if not named or os.path.basename(named.replace("\\", "/")).lower() == target:
            return digest
    return ""


def _asset(dict_value: Mapping) -> ReleaseAsset | None:
    name = str(dict_value.get("name") or "").strip()
    url = str(dict_value.get("browser_download_url")
              or dict_value.get("url") or "").strip()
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
    zips = [item for item in zips
            if "source" not in item.name.lower()
            and not item.name.lower().startswith("vanta-source")]
    # Prefer the Windows build when a release also ships other zips.
    zips.sort(key=lambda item: (0 if "windows" in item.name.lower()
                                or "win" in item.name.lower() else 1,
                                item.name.lower()))
    asset = zips[0] if zips else None
    checksum_asset = None
    for item in assets:
        lower = item.name.lower()
        if item is asset:
            continue
        if ("sha256" in lower or "checksum" in lower
                or lower.endswith(".sha256")):
            checksum_asset = item
            break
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
        if asset is not None else None,
        checksum_asset=checksum_asset,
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
    return urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
    })


def check_for_update(current: object, *, repo: object = None,
                     opener: Callable | None = None,
                     timeout: float = REQUEST_TIMEOUT) -> UpdateCheck:
    """Read the latest release from a public GitHub repository.

    No token is read and no token is sent. A missing network, a 404, a rate
    limit or malformed JSON all come back as an `UpdateNetworkError` or
    `ReleaseError` with a short sentence, never a traceback.
    """
    wanted = normalise_repo(repo or os.environ.get("VANTA_UPDATE_REPO")
                            or DEFAULT_REPO)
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
                "does not exist (%s)" % wanted) from exc
        if exc.code in (403, 429):
            raise UpdateNetworkError(
                "GitHub rate limit reached (HTTP %s); try again later"
                % exc.code) from exc
        raise UpdateNetworkError(
            "GitHub returned HTTP %s for %s" % (exc.code, wanted)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise UpdateNetworkError(
            "could not reach GitHub: %s" % reason) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReleaseError("GitHub returned invalid JSON") from exc
    return parse_release(payload, current, wanted)


def format_check(check: UpdateCheck, language: str = "en") -> str:
    """The console report, in the same two languages as the page."""
    spanish = str(language).lower().startswith("es")
    if check.available:
        first = ("Actualización disponible: %s -> %s"
                 if spanish else "Update available: %s -> %s")
        first = first % (check.current, check.version)
    else:
        first = ("VANTA %s está al día" % check.current
                 if spanish else "VANTA %s is up to date" % check.current)
    lines = [first]
    if check.published:
        lines.append(("Publicada: %s" % check.date if spanish
                      else "Published: %s" % check.date))
    if check.available and check.changelog:
        lines.append("")
        lines.append("Cambios:" if spanish else "Changes:")
        lines.append(check.changelog)
    if check.available and check.asset is None:
        lines.append("No zip asset was published." if not spanish
                     else "La release no publica ningún zip.")
    return "\n".join(lines)


def expected_sha256(check: UpdateCheck, *, opener: Callable | None = None,
                    timeout: float = REQUEST_TIMEOUT) -> str:
    """The hash the release publishes for its zip, or raise."""
    if check.asset is None:
        raise ReleaseError("the release has no zip asset")
    if check.asset.sha256:
        return check.asset.sha256
    if check.checksum_asset is not None:
        opener = opener or urllib.request.urlopen
        try:
            response = opener(_request(check.checksum_asset.url),
                              timeout=timeout)
            text = _read(response, 1024 * 1024).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            raise UpdateNetworkError(
                "could not download the SHA-256 file: HTTP %s" % exc.code) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise UpdateNetworkError(
                "could not download the SHA-256 file: %s" % exc) from exc
        digest = _checksum_from_text(text, check.asset.name)
        if digest:
            return digest
    raise ReleaseError("the release does not publish a SHA-256 for %s"
                       % check.asset.name)


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _payload_name(check: UpdateCheck) -> str:
    if check.asset is None:
        raise ReleaseError("the release has no zip asset")
    name = os.path.basename(check.asset.name.replace("\\", "/"))
    if not name or name in (".", ".."):
        raise ReleaseError("the release zip has no usable file name")
    return name


def _copy_response(response, path: str, total_hint: int = 0,
                   progress: Callable[[int, int], None] | None = None) -> int:
    total = total_hint
    header = getattr(response, "headers", None)
    if header is not None:
        try:
            total = max(total, int(header.get("Content-Length") or 0))
        except (TypeError, ValueError):
            total = total_hint
    done = 0
    try:
        with open(path, "wb") as out:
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
            if (not parts or raw.startswith("/") or ".." in parts
                    or (parts and ":" in parts[0])):
                raise ReleaseError("the update zip contains an unsafe path: %s"
                                   % info.filename)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ReleaseError("the update zip contains a symlink: %s"
                                   % info.filename)
            target = os.path.abspath(os.path.join(root, *parts))
            if os.path.commonpath((root, target)) != root:
                raise ReleaseError("the update zip escapes its folder: %s"
                                   % info.filename)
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
        entries = [item for item in os.listdir(folder)
                   if item not in ("__MACOSX", ".DS_Store")]
    except OSError:
        return folder
    visible = [item for item in entries if not item.startswith(".")]
    if len(visible) == 1:
        only = os.path.join(folder, visible[0])
        if os.path.isdir(only):
            return only
    return folder


def download_update(check: UpdateCheck, *, opener: Callable | None = None,
                    timeout: float = DOWNLOAD_TIMEOUT,
                    progress: Callable[[int, int], None] | None = None,
                    temp_dir: str | None = None) -> Downloaded:
    """Download, hash and only then extract one release zip.

    A missing or different SHA-256 throws the downloaded files away. The
    extracted folder is for staging only; nothing in it is executed.
    """
    if check.asset is None:
        raise ReleaseError("the release has no zip asset")
    opener = opener or urllib.request.urlopen
    folder = tempfile.mkdtemp(prefix="vanta-update-", dir=temp_dir)
    archive = os.path.join(folder, _payload_name(check))
    extracted = os.path.join(folder, "payload")
    try:
        try:
            response = opener(_request(check.asset.url), timeout=timeout)
            _copy_response(response, archive, check.asset.size, progress)
        except urllib.error.HTTPError as exc:
            raise UpdateNetworkError(
                "could not download the update: HTTP %s" % exc.code) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise UpdateNetworkError(
                "could not download the update: %s" % reason) from exc
        actual = sha256_file(archive)
        expected = expected_sha256(check, opener=opener, timeout=timeout)
        if actual != expected:
            raise ChecksumError(
                "SHA-256 does not match: expected %s, got %s"
                % (expected, actual))
        root = extract_zip(archive, extracted)
        return Downloaded(check=check, archive=archive, root=root,
                          sha256=actual, temp_dir=folder)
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
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))


def update_dir(data_dir: str | None = None) -> str:
    path = os.path.join(_data_dir(data_dir), "updates")
    os.makedirs(path, exist_ok=True)
    return path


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


def stage_update(downloaded: Downloaded, *, data_dir: str | None = None,
                 target: str | None = None) -> dict:
    """Keep a verified extraction for the next start of the app."""
    root = _data_dir(data_dir)
    updates = update_dir(root)
    pending = os.path.join(updates, "pending")
    old = os.path.join(updates, "pending-old")
    if os.path.isdir(old):
        shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(pending):
        os.replace(pending, old)
    try:
        os.makedirs(pending, exist_ok=True)
        shutil.copytree(downloaded.root, os.path.join(pending, "payload"),
                        dirs_exist_ok=True)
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
        with open(os.path.join(pending, "pending.json"), "w",
                  encoding="utf-8") as handle:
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
        return os.path.commonpath((os.path.abspath(path),
                                   os.path.abspath(folder))) == os.path.abspath(folder)
    except ValueError:
        return False


def apply_extracted(source: str, target: str, *,
                    data_dir: str | None = None) -> list[str]:
    """Copy the program files over `target` without deleting any file.

    User data lives in `data_dir`; a destination inside it is never written.
    The update is copied through a temporary name and then replaced, so a
    locked file leaves the old one in place instead of a half-written exe.
    Existing program files are backed up first; a failure in a later replace
    restores every file already changed, so a mixed install is not left behind.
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
                    raise ReleaseError("update file escapes the install folder: %s"
                                       % relative)
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                backup_path = os.path.join(backup, relative)
                if os.path.exists(target_path):
                    os.makedirs(os.path.dirname(backup_path), exist_ok=True)
                    shutil.copy2(target_path, backup_path)
                temporary = target_path + ".vanta-new"
                shutil.copy2(source_path, temporary)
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


def apply_pending_update(*, data_dir: str | None = None,
                         target: str | None = None,
                         guard: Callable[[], bool] | None = None,
                         installed: object = None) -> ApplyResult | None:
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
            destination = os.path.abspath(
                target or payload.get("target") or install_root())
            payload_dir = os.path.join(folder, "payload")
            # A payload that cannot replace the program would close the app
            # and leave the same version behind. Refuse it now, with the
            # staged files still in place for a later, correct download.
            if (os.path.isfile(os.path.join(destination, "VANTA.exe"))
                    and not os.path.isfile(
                        os.path.join(payload_root(payload_dir), "VANTA.exe"))):
                raise UpdateError(
                    "the update payload has no VANTA.exe for this install")
            copied = apply_extracted(payload_dir,
                                     destination, data_dir=room)
            result = ApplyResult(version=str(payload["version"]),
                                 target=destination, copied=tuple(copied))
            shutil.rmtree(folder, ignore_errors=True)
            return result
    except TimeoutError as exc:
        raise UpdateBlocked("another update is already being applied") from exc
    except OSError as exc:
        raise UpdateError("could not reserve the update step: %s" % exc) from exc


def _swap_log(message: str, data_dir: str | None = None) -> None:
    """One line in the same apply log the helper writes."""
    try:
        with open(os.path.join(update_dir(data_dir), "apply.log"), "a",
                  encoding="utf-8") as handle:
            handle.write("%s swap: %s\n"
                         % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except OSError:
        pass


def _swap_error(exc: BaseException) -> str:
    parts = [str(exc) or type(exc).__name__]
    winerror = getattr(exc, "winerror", None)
    if winerror is not None:
        parts.append("winerror=%s" % winerror)
    return " | ".join(parts)


def _swap_names(target: str) -> tuple[str, str, str]:
    exe = os.path.join(os.path.abspath(target), "VANTA.exe")
    return exe, exe + ".old", exe + ".new"


def cleanup_swap(target: str | None = None, *,
                 data_dir: str | None = None) -> list[str]:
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
        try:
            os.remove(old)
            done.append("removed VANTA.exe.old")
        except OSError as exc:
            done.append("VANTA.exe.old left for the next start: %s"
                        % _swap_error(exc))
    if os.path.isfile(new):
        try:
            os.remove(new)
            done.append("removed VANTA.exe.new")
        except OSError as exc:
            done.append("VANTA.exe.new left for the next start: %s"
                        % _swap_error(exc))
    for line in done:
        _swap_log(line, data_dir)
    return done


def swap_in_place(payload_folder: str, target: str | None = None, *,
                  data_dir: str | None = None, clear: bool = True) -> SwapResult:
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
        return SwapResult(False, destination, exe,
                          "the staged update has no VANTA.exe")
    try:
        if os.path.getsize(source) <= 0:
            raise OSError("the staged VANTA.exe is empty")
        os.makedirs(destination, exist_ok=True)
        shutil.copy2(source, new)
        if os.path.getsize(new) != os.path.getsize(source):
            raise OSError("the staged VANTA.exe was copied short")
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
        if name.lower() in ("settings.json", "learning.json"):
            continue
        try:
            shutil.copy2(source_path, os.path.join(destination, name))
        except OSError as exc:
            _swap_log("kept the old %s: %s" % (name, _swap_error(exc)),
                      data_dir)
    if clear:
        clear_pending(data_dir)
    _swap_log("replaced VANTA.exe; the next start removes VANTA.exe.old",
              data_dir)
    return SwapResult(True, destination, exe)


def clear_pending(data_dir: str | None = None) -> None:
    folder = os.path.join(update_dir(data_dir), "pending")
    shutil.rmtree(folder, ignore_errors=True)


__all__ = [
    "ApplyResult",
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
    "SemVer",
    "UpdateBlocked",
    "UpdateCheck",
    "UpdateError",
    "UpdateNetworkError",
    "apply_extracted",
    "apply_pending_update",
    "check_for_update",
    "cleanup_swap",
    "clear_pending",
    "compare_versions",
    "download_update",
    "expected_sha256",
    "extract_zip",
    "format_check",
    "install_root",
    "is_newer",
    "normalise_repo",
    "PROTECTED_TOP",
    "parse_release",
    "parse_version",
    "payload_root",
    "pending_update",
    "sha256_file",
    "stage_update",
    "swap_in_place",
    "update_dir",
]
