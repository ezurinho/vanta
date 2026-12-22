"""Download a third-party ONNX detector into `models/`, after a licence gate.

The community Brawl Stars models are not ours and most of them are not
redistributable under VANTA's MIT licence. This script is the supported way to
put one on this machine without committing it:

    python scripts/fetch_model.py --url https://example/model.onnx \
        --sha256 <64 hex characters> --license "CC BY-NC 4.0" --accept-license

The file lands in `models/`, which `.gitignore` keeps out of git. `--sha256`
is required for `--url`: a model is executed by ONNX Runtime, so an
unverified download is refused instead of being marked as installed. The
`pyla-specific` preset carries its own pinned hash. No public model checked
for this project passed both a clear licence and the seven-class contract.
The one shape-compatible export found is available as the `pyla-specific`
preset; its licence is unresolved, so the preset exists for a local
experiment only and still requires `--accept-license`.

`--classes` reads the class names embedded in the ONNX metadata and writes a
per-model `<name>.classes.json` sidecar. `vanta.core.model` uses that sidecar
for this model only, so a folder with several models cannot mix their orders.

It writes `<model>.license.txt` beside the ignored weight with the source, the
accepted licence and the hash. This script never launches the model, opens a
window, or sends input. It only downloads bytes and verifies them.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core.model import classes_sidecar  # noqa: E402

MODELS = os.path.join(ROOT, "models")
CHUNK = 1024 * 1024

# The only public export inspected here that answers the seven live classes and
# the 640x640 input. Its ONNX metadata says AGPL-3.0 while PylaAI's repository
# says CC BY-NC 4.0, so this is not a licence to redistribute it. The hash is
# the one measured on 2026-12-06; a changed file is refused.
PRESETS = {
    "pyla-specific": {
        "name": "PylaSpecificBrawlerDetectorV1.onnx",
        "url": ("https://raw.githubusercontent.com/AngelFireLA/"
                "BrawlStarsBotMaking/main/models/specific%20brawler%20"
                "detection/.onnx/PylaSpecificBrawlerDetectorV1.onnx"),
        "sha256": ("ae2c5ed08d65e214e90ca8d7feed95d488b204174c58a5d4845c5b7c"
                   "b65541b7"),
        "license": ("AGPL-3.0 in the ONNX metadata; PylaAI's repository says "
                    "CC BY-NC 4.0; unresolved conflict, local use only"),
    },
}


def model_name(url: str, name: str | None = None) -> str:
    """A safe `.onnx` filename, from `--name` or the URL's last path part."""
    value = name or os.path.basename(urllib.parse.urlparse(url).path)
    value = os.path.basename(value or "")
    if not value:
        raise ValueError("cannot name the model: pass --name")
    if not value.lower().endswith(".onnx"):
        value += ".onnx"
    return value


def read_onnx_classes(path: str) -> list[str]:
    """The class order embedded in an Ultralytics ONNX export.

    It is in the `names` metadata as a Python dict string. Reading it means a
    downloaded model can be loaded without asking the operator to paste 99
    names into `--model-classes` and hoping the order is right.
    """
    try:
        import onnxruntime
    except ImportError as error:
        raise RuntimeError(
            'reading classes needs onnxruntime: python -m pip install -e ".[live]"'
        ) from error
    session = onnxruntime.InferenceSession(
        path, providers=["CPUExecutionProvider"])
    raw = session.get_modelmeta().custom_metadata_map.get("names", "")
    if not raw:
        raise ValueError("the ONNX file has no names metadata")
    try:
        names = ast.literal_eval(raw)
    except (SyntaxError, ValueError) as error:
        raise ValueError("the ONNX names metadata is not a Python mapping") from error
    if isinstance(names, dict):
        try:
            keys = sorted(names, key=lambda key: int(key))
        except (TypeError, ValueError) as error:
            raise ValueError("the ONNX class keys are not integers") from error
        values = [str(names[key]).strip() for key in keys]
    elif isinstance(names, list):
        values = [str(name).strip() for name in names]
    else:
        raise ValueError("the ONNX names metadata is not a list or mapping")
    if not values or any(not name for name in values):
        raise ValueError("the ONNX names metadata has an empty class name")
    return values


def download(url: str, name: str, license_text: str, accepted: bool,
             sha256: str | None = None, models_dir: str | None = None,
             opener=urllib.request.urlopen) -> str:
    """Download one model and return its path.

    The licence has to be accepted explicitly; a missing `--accept-license` is
    a refusal, not a prompt. A hash mismatch removes the partial file, so a
    failed download never leaves something that looks like a working weight.
    """
    if not accepted:
        raise PermissionError(
            "licence not accepted: read the licence and pass --accept-license")
    if not url.lower().startswith("https://"):
        raise ValueError("the model URL must be https://")
    if sha256 is None or not str(sha256).strip():
        raise ValueError(
            "a SHA-256 is required to install a model (pass --sha256 or use --preset)")
    sha256 = str(sha256).strip().lower()
    if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
        raise ValueError("--sha256 must be 64 hexadecimal characters")
    folder = models_dir or MODELS
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, name)
    if os.path.exists(target):
        raise FileExistsError("%s exists; remove it before downloading" % target)
    partial = target + ".part"
    digest = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "vanta-fetch-model/1"})
    try:
        with opener(request, timeout=60) as response, open(partial, "wb") as handle:
            while True:
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
                handle.write(chunk)
        if digest.hexdigest() != sha256:
            raise ValueError(
                "sha256 mismatch: expected %s, got %s" % (sha256, digest.hexdigest()))
        os.replace(partial, target)
        # Keep the accepted licence beside the ignored weight. The operator can
        # audit later what this file was downloaded under; it is never committed.
        try:
            with open(target + ".license.txt", "w", encoding="utf-8") as handle:
                handle.write("source: %s\nlicense: %s\nsha256: %s\n"
                             % (url, license_text, digest.hexdigest()))
        except OSError:
            pass
    except Exception:
        try:
            os.remove(partial)
        except OSError:
            pass
        raise
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_model.py",
        description="Download a licensed third-party ONNX model into models/.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="https URL of the .onnx file")
    source.add_argument("--preset", choices=sorted(PRESETS),
                        help="a known model with its own licence and hash")
    parser.add_argument("--name", default=None,
                        help="filename under models/ (default: from the URL)")
    parser.add_argument("--sha256", default=None,
                        help="expected SHA-256, 64 hex characters (required for --url; overrides a preset)")
    parser.add_argument("--license", default=None, dest="license_text",
                        help="the licence you are accepting, e.g. 'CC BY-NC 4.0'")
    parser.add_argument("--accept-license", action="store_true",
                        help="confirm that you have read the licence and accept it")
    parser.add_argument("--classes", action="store_true",
                        help="write <model>.classes.json from the ONNX metadata")
    args = parser.parse_args(argv)

    preset = PRESETS.get(args.preset) if args.preset else None
    url = preset["url"] if preset else args.url
    license_text = preset["license"] if preset else args.license_text
    if not license_text:
        parser.error("--license is required unless you use --preset")
    digest = args.sha256 or (preset["sha256"] if preset else None)
    if not digest:
        print("fetch_model: --sha256 is required for --url "
              "(or use --preset with its pinned hash)")
        return 2
    try:
        name = model_name(url, args.name or (preset["name"] if preset else None))
    except ValueError as error:
        print("fetch_model: %s" % error)
        return 2
    print("model:   %s" % name)
    print("licence: %s" % license_text)
    if not args.accept_license:
        print("refused: read the licence and repeat with --accept-license")
        return 2
    try:
        path = download(url, name, license_text, True, sha256=digest)
    except (OSError, ValueError, PermissionError) as error:
        print("fetch_model: %s" % error)
        return 1
    print("saved:   %s (%d bytes)" % (path, os.path.getsize(path)))
    if args.classes:
        try:
            names = read_onnx_classes(path)
            sidecar = classes_sidecar(path)
            with open(sidecar, "w", encoding="utf-8") as handle:
                json.dump(names, handle, indent=2)
                handle.write("\n")
        except Exception as error:  # noqa: BLE001 - ONNX Runtime invalidity
            print("classes: %s" % error)
            return 1
        print("classes: %d -> %s" % (len(names), sidecar))
    print("next:    python -m vanta.live --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
