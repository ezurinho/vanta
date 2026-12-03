"""Tiny client for Pyla's local web UI (127.0.0.1:5185).

The UI authenticates with the `X-Pyla-UI-Token` header alone: the token lives in
a meta tag of the page Pyla serves, and it is minted again on every start, so a
403 means "re-read the page", not "wrong password". No cookies are needed (the
calls keep working with the jar deleted), which is why there is no jar here.

Only stdlib: this has to keep working with the interpreter that ships with the
machine, not with whatever is installed in a venv.
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("PYLA_BASE", "http://127.0.0.1:5185")
ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = ROOT / ".pyla-index.html"

_TOKEN_RE = re.compile(r'name="pyla-ui-token"\s+content="([^"]+)"')


class PylaError(RuntimeError):
    """The UI answered, but not with what we asked for."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def read_token():
    try:
        html = INDEX_HTML.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise PylaError("no .pyla-index.html to read the UI token from: %s" % exc) from exc
    match = _TOKEN_RE.search(html)
    if not match:
        raise PylaError("the UI token is not in .pyla-index.html")
    return match.group(1)


def refresh_page():
    """Re-download the UI page, which carries the token of this run."""
    with urllib.request.urlopen(BASE + "/", timeout=15) as response:
        html = response.read().decode("utf-8", "replace")
    INDEX_HTML.write_text(html, encoding="utf-8")
    return read_token()


def request(method, path, payload=None, timeout=25, token=None, retry=True):
    """Call the UI and return the decoded JSON body.

    Raises PylaError on a non-2xx answer or a body that is not JSON, so callers
    can tell "the app is down" (URLError, OSError) from "the app said no".
    """
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    headers["X-Pyla-UI-Token"] = token or read_token()
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        # 403 is the token case: the app restarted since the page was saved.
        if exc.code == 403 and retry:
            try:
                fresh = refresh_page()
            except OSError:
                fresh = None
            if fresh:
                return request(method, path, payload, timeout, fresh, retry=False)
        try:
            detail = json.loads(body.decode("utf-8"))
            message = detail.get("message") or detail.get("code") or body[:200]
        except (ValueError, AttributeError):
            message = body[:200]
        raise PylaError("%s %s -> %s: %s" % (method, path, exc.code, message),
                        exc.code) from exc
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        raise PylaError("%s %s answered with something that is not JSON"
                        % (method, path)) from None


def get(path, **kwargs):
    return request("GET", path, **kwargs)


def post(path, payload=None, **kwargs):
    return request("POST", path, payload, **kwargs)


def put(path, payload=None, **kwargs):
    return request("PUT", path, payload, **kwargs)


def delete(path, **kwargs):
    return request("DELETE", path, **kwargs)


def runtime_status(token=None):
    return get("/api/runtime/status", token=token).get("runtime") or {}


def queue_items(token=None):
    return get("/api/queue", token=token).get("items") or []


def player_stats(token=None):
    """`stats` is keyed by brawler and only lists the ones the account owns."""
    tag = get("/api/bootstrap", token=token).get("settings", {}).get("general", {}).get("player_tag") or ""
    if not tag:
        raise PylaError("the profile has no player tag configured")
    info = get("/api/player-info?tag=" + urllib.parse.quote(tag, safe=""), token=token)
    if not info.get("ok"):
        raise PylaError("player info failed: %s" % info.get("message"))
    return {"tag": info.get("player_tag"), "trophies": info.get("total_trophies"), "brawlers": info.get("stats") or {}}
