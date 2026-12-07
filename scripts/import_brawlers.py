"""Build the full brawler roster and its portraits.

The live game has 109 brawlers; the app used to ship 36 hand-written ones. This
script reads the facts instead of guessing them:

- `PylaAI/cfg/brawlers_info.json` (CC BY-NC 4.0) for the real safe, attack and
  super ranges, the projectile speeds and radii, the super type, the walls each
  attack ignores, the hold time and the move speed. Ranges are pixels at the
  config's 60 px tile, which is what the playstyle API converts from.
- `https://api.brawlapi.com/v1/brawlers` for the display name and the class
  (Tank, Marksman, Artillery, Assassin, Support, Controller, Damage Dealer),
  which is what a mode's needs are written against.
- Brawlify's public CDN repository (MIT), `Brawlify/CDN`, for the 170x170
  borderless face of every brawler, looked up by its game id (`16000xxx`).
  `BrawlAPI` names the id for every released brawler, and `FACE_IDS` carries
  the one the API's cached list does not name yet (Thunder Frogs, `16000111`).
  The running Pyla client is only a fallback: its faces are the same art.

Everything lands in `assets/roster.json` (roles, reach, traits, kits, rarity)
and `assets/brawlers/**` (source PNG + the four Lanczos sizes the Tk UI reads).
Run from the project root:

    python scripts/import_brawlers.py

The art is Supercell's and is used only to identify a brawler locally; see
`assets/brawlers/SOURCES.md`.
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
FACES = os.path.join(ASSETS, "brawlers")
INFO_URL = "https://raw.githubusercontent.com/PylaAI/PylaAI/main/cfg/brawlers_info.json"
CLASS_URL = "https://api.brawlapi.com/v1/brawlers"
PYLA_BASE = os.environ.get("PYLA_BASE", "http://127.0.0.1:5185").rstrip("/")
FACE_CDN = "https://raw.githubusercontent.com/Brawlify/CDN/master/brawlers/borderless/%s.png"
USER_AGENT = "VANTA/0.3 roster import (personal, local)"
SIZES = (26, 34, 38, 50)
TILE = 60.0

KIT_KEYS = ("safe_range", "attack_range", "super_range", "speed",
            "attack_projectile_speed", "attack_projectile_radius",
            "super_projectile_speed", "super_projectile_radius", "super_type",
            "ignore_walls_for_attacks", "ignore_walls_for_supers", "hold_attack")
BULL = {"safe_range": 210, "attack_range": 341, "super_range": 704,
        "speed": 720, "super_type": "charge", "hold_attack": 0,
        "ignore_walls_for_attacks": False, "ignore_walls_for_supers": True}

# The 36 hand-written brawlers keep the roles and traits their modes were
# tuned against; only the ids change to the Pyla slugs (no underscores), so a
# playstyle's `current_brawler` answers the same key the game sends.
PRESERVE = {
    "bull": ("Bull", "tank", "short",
             {"tank": 0.95, "burst": 0.80, "mobility": 0.45, "wall_break": 0.30}),
    "elprimo": ("El Primo", "tank", "short",
                {"tank": 0.90, "mobility": 0.85, "burst": 0.60}),
    "rosa": ("Rosa", "tank", "short",
             {"tank": 1.00, "sustain": 0.80, "control": 0.30}),
    "darryl": ("Darryl", "tank", "short",
               {"tank": 0.85, "mobility": 0.80, "burst": 0.75}),
    "frank": ("Frank", "tank", "mid",
              {"tank": 1.00, "control": 0.70, "burst": 0.45}),
    "bibi": ("Bibi", "tank", "short",
             {"tank": 0.80, "mobility": 0.70, "control": 0.45}),
    "shelly": ("Shelly", "damage", "short",
               {"burst": 0.90, "tank": 0.45, "control": 0.35}),
    "colt": ("Colt", "damage", "long",
             {"dps": 0.95, "range": 0.80, "wall_break": 0.55}),
    "nita": ("Nita", "damage", "mid",
             {"dps": 0.80, "summon": 0.75, "sustain": 0.30}),
    "jessie": ("Jessie", "damage", "mid",
               {"dps": 0.75, "control": 0.60, "summon": 0.65, "range": 0.50}),
    "penny": ("Penny", "damage", "mid",
              {"dps": 0.70, "control": 0.65, "range": 0.60}),
    "carl": ("Carl", "damage", "mid",
             {"dps": 0.85, "mobility": 0.50, "range": 0.50}),
    "piper": ("Piper", "sniper", "long",
              {"range": 1.00, "burst": 0.90, "mobility": 0.30}),
    "brock": ("Brock", "sniper", "long",
              {"range": 0.90, "burst": 0.90, "wall_break": 0.75}),
    "belle": ("Belle", "sniper", "long",
              {"range": 0.95, "burst": 0.70, "control": 0.50}),
    "mandy": ("Mandy", "sniper", "long",
              {"range": 1.00, "burst": 0.95}),
    "bea": ("Bea", "sniper", "long",
            {"range": 0.90, "burst": 1.00}),
    "nani": ("Nani", "sniper", "long",
             {"range": 0.85, "burst": 0.85}),
    "barley": ("Barley", "thrower", "mid",
               {"control": 0.80, "splash": 0.90, "range": 0.70}),
    "dynamike": ("Dynamike", "thrower", "mid",
                 {"splash": 0.85, "burst": 0.80, "wall_break": 0.70}),
    "tick": ("Tick", "thrower", "mid",
             {"control": 0.80, "splash": 0.80, "range": 0.65}),
    "sprout": ("Sprout", "thrower", "long",
               {"control": 0.85, "wall_break": 0.60, "range": 0.70}),
    "grom": ("Grom", "thrower", "long",
             {"splash": 0.80, "range": 0.75, "control": 0.50}),
    "mrp": ("Mr. P", "thrower", "long",
            {"control": 0.90, "summon": 0.80, "range": 0.65}),
    "leon": ("Leon", "assassin", "mid",
             {"mobility": 0.90, "burst": 0.80, "stealth": 0.90}),
    "edgar": ("Edgar", "assassin", "short",
              {"mobility": 0.95, "burst": 0.85, "sustain": 0.50}),
    "buzz": ("Buzz", "assassin", "short",
             {"mobility": 0.90, "control": 0.60, "burst": 0.70}),
    "stu": ("Stu", "assassin", "mid",
            {"mobility": 1.00, "burst": 0.70}),
    "crow": ("Crow", "assassin", "mid",
             {"mobility": 0.90, "control": 0.50, "range": 0.60}),
    "mortis": ("Mortis", "assassin", "short",
               {"mobility": 0.95, "burst": 0.80, "sustain": 0.40}),
    "poco": ("Poco", "support", "mid",
             {"heal": 0.90, "sustain": 0.75, "control": 0.30, "range": 0.40}),
    "pam": ("Pam", "support", "mid",
            {"heal": 0.80, "sustain": 0.90, "control": 0.40, "range": 0.50}),
    "gene": ("Gene", "support", "mid",
             {"control": 0.90, "burst": 0.50, "range": 0.60}),
    "tara": ("Tara", "support", "mid",
             {"control": 0.85, "burst": 0.60, "sustain": 0.30}),
    "emz": ("Emz", "support", "mid",
            {"control": 0.90, "sustain": 0.50, "splash": 0.50}),
    "sandy": ("Sandy", "support", "mid",
              {"control": 0.80, "sustain": 0.55, "mobility": 0.50}),
}
PRESERVE_ORDER = list(PRESERVE)
ALIASES = {"el_primo": "elprimo", "mr_p": "mrp", "8_bit": "8bit",
           "r_t": "rt", "larry_lawrie": "larrylawrie",
           "thunder_frogs": "thunderfrogs"}
CLASS_ROLE = {
    "Tank": "tank",
    "Marksman": "sniper",
    "Artillery": "thrower",
    "Assassin": "assassin",
    "Support": "support",
}
DISPLAY_FALLBACK = {
    "8bit": "8-Bit", "elprimo": "El Primo", "mrp": "Mr. P",
    "rt": "R-T", "larrylawrie": "Larry & Lawrie",
    "thunderfrogs": "Thunder Frogs", "clancy": "Clancy",
}
# The one brawler BrawlAPI's cached list predates. Id, class and rarity come
# from the November 2026 release notes; the kit itself comes from Pyla's file.
FACE_IDS = {"thunderfrogs": "16000111"}
EXTRA_CLASS = {"thunderfrogs": "Artillery"}
EXTRA_RARITY = {"thunderfrogs": "Legendary"}


def norm(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return re.sub(r"[^a-z0-9]", "", text.encode("ascii", "ignore").decode().lower())


def fetch(url: str, timeout: float = 30.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def face_id(item: dict):
    """The game id at the end of an `imageUrl2` path, or None."""
    match = re.search(r"/borderless/(\d+)\.png", str(item.get("imageUrl2") or ""))
    return match.group(1) if match else None


def tiles(kit: dict) -> float:
    return float(kit.get("attack_range") or 0.0) / TILE


def clamp(value: float) -> float:
    return round(max(0.0, min(1.0, float(value))), 2)


def role_for(slug: str, kit: dict, classes: dict) -> str:
    if slug in PRESERVE:
        return PRESERVE[slug][1]
    name = CLASS_ROLE.get(classes.get(slug) or "")
    if name:
        if name == "damage" and tiles(kit) >= 8.5:
            return "sniper"
        return name
    kind = classes.get(slug) or ""
    if kind == "Controller":
        return "thrower" if kit.get("ignore_walls_for_attacks") else "support"
    if kind == "Damage Dealer":
        return "sniper" if tiles(kit) >= 8.5 else "damage"
    # No class in the API (Thunder Frogs): the kit still says what it is.
    if kit.get("ignore_walls_for_attacks") and tiles(kit) >= 5.0:
        return "thrower"
    if tiles(kit) >= 8.5:
        return "sniper"
    if tiles(kit) <= 4.0 and kit.get("super_type") == "charge":
        return "tank"
    return "damage"


def reach_for(kit: dict) -> str:
    reach = tiles(kit)
    if reach <= 4.0:
        return "short"
    if reach <= 6.5:
        return "mid"
    return "long"


def traits_for(role: str, kit: dict) -> dict:
    """0..1 traits for a brawler the roster did not have before.

    They are the kit's own numbers, not a guess about a card: range from the
    attack range, mobility from the move speed, the role's job from the class,
    and the kit's flags (walls, a summon, a lobbed shot) on top. `fit_score`
    is a dot product over these, and the card explains itself with them.
    """
    speed = float(kit.get("speed") or 720.0)
    values = {
        "range": clamp((tiles(kit) - 3.0) / 7.0),
        "mobility": clamp((speed - 650.0) / 170.0),
        "tank": 1.0 if role == "tank" else 0.0,
        "dps": 0.75 if role in ("damage", "assassin", "sniper") else 0.35,
        "burst": 0.8 if role in ("sniper", "assassin", "damage") else 0.4,
        "control": 0.85 if role in ("thrower", "support") else 0.30,
        "sustain": 0.7 if role in ("support", "tank") else 0.2,
        "heal": 0.65 if role == "support" else 0.0,
        "splash": 0.85 if role == "thrower" else 0.0,
        "wall_break": 0.80 if kit.get("ignore_walls_for_attacks") else
                      (0.40 if kit.get("ignore_walls_for_supers") else 0.0),
        "summon": 0.80 if kit.get("super_type") == "spawnable" else 0.0,
        "stealth": 0.70 if role == "assassin" else 0.0,
    }
    return {key: value for key, value in values.items() if value}


def kit_from(raw: dict) -> dict:
    """The paid client's kit fields, with Bull's value for anything it omits."""
    kit = dict(BULL)
    for key in KIT_KEYS:
        value = raw.get(key)
        if value is not None:
            kit[key] = value
    for key in ("safe_range", "attack_range", "super_range", "speed"):
        try:
            kit[key] = float(kit[key])
        except (TypeError, ValueError):
            kit[key] = float(BULL.get(key, 0.0))
    return {key: kit.get(key) for key in KIT_KEYS}


def main() -> int:
    print("reading the real kits from %s" % INFO_URL)
    try:
        info = json.loads(fetch(INFO_URL, 60.0).decode("utf-8"))
        classes_payload = json.loads(fetch(CLASS_URL, 60.0).decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError) as error:
        print("cannot read the brawler facts: %s" % (error,), file=sys.stderr)
        print("nothing was changed. Check the network and try again.", file=sys.stderr)
        return 1
    if not isinstance(info, dict) or not info:
        print("the kit file is empty; nothing was changed", file=sys.stderr)
        return 1
    classes = dict(EXTRA_CLASS)
    display = dict(DISPLAY_FALLBACK)
    rarity = dict(EXTRA_RARITY)
    urls = {}
    for item in classes_payload.get("list") or []:
        box = item.get("class") or {}
        kind = box.get("name") if isinstance(box, dict) else str(box)
        keys = [norm(item.get("path")), norm(item.get("name"))]
        for key in keys:
            if not key:
                continue
            if kind:
                classes.setdefault(key, kind)
            display.setdefault(key, item.get("name"))
            if isinstance(item.get("rarity"), dict):
                rarity.setdefault(key, item["rarity"].get("name"))
            if item.get("imageUrl2"):
                urls.setdefault(key, item["imageUrl2"])

    roster = []
    kits = {}
    rarities = {}
    face_ids = {}
    for slug in PRESERVE_ORDER:
        if slug not in info:
            print("the kit file lost %s; nothing was changed" % slug, file=sys.stderr)
            return 1
    ordered = PRESERVE_ORDER + sorted(k for k in info if k not in PRESERVE)
    for slug in ordered:
        raw = info[slug] or {}
        kit = kit_from(raw)
        if slug in PRESERVE:
            name, role, reach, traits = PRESERVE[slug]
        else:
            name = DISPLAY_FALLBACK.get(slug) or display.get(norm(slug)) or slug.title()
            role = role_for(slug, kit, classes)
            reach = reach_for(kit)
            traits = traits_for(role, kit)
        roster.append({"id": slug, "name": name, "role": role,
                       "reach": reach, "traits": traits,
                       "rarity": rarity.get(norm(slug)) or ""})
        kits[slug] = kit
        rarities[slug] = rarity.get(norm(slug)) or ""
        face_ids[slug] = (FACE_IDS.get(slug)
                          or face_id({"imageUrl2": urls.get(norm(slug))}) or "")

    os.makedirs(ASSETS, exist_ok=True)
    data = {"version": 1,
            "source": {"kits": INFO_URL, "classes": CLASS_URL,
                       "faces": FACE_CDN % "<game id>"},
            "brawlers": roster, "kits": kits, "face_ids": face_ids}
    with open(os.path.join(ASSETS, "roster.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("assets/roster.json: %d brawlers" % len(roster))

    try:
        from PIL import Image
    except ImportError:
        print("Pillow is missing; roster.json is written, faces were left alone.\n"
              "Install the test extras (`pip install -e .[test]`) and run again.",
              file=sys.stderr)
        return 1

    os.makedirs(FACES, exist_ok=True)
    wanted = {entry["id"] for entry in roster}
    removed = 0
    for folder in (FACES,) + tuple(os.path.join(FACES, str(size)) for size in SIZES):
        for name in os.listdir(folder):
            if not name.endswith(".png"):
                continue
            stem = name[:-4]
            if stem in wanted:
                continue
            try:
                os.remove(os.path.join(folder, name))
                removed += 1
            except OSError:
                pass
    stored_ids = {}
    try:
        with open(os.path.join(ASSETS, "roster.json"), encoding="utf-8") as fh:
            stored = json.load(fh)
        if isinstance(stored, dict) and isinstance(stored.get("face_ids"), dict):
            stored_ids = stored["face_ids"]
    except (OSError, ValueError):
        stored_ids = {}
    missing_icons = []
    for entry in roster:
        slug = entry["id"]
        source = os.path.join(FACES, slug + ".png")
        game_id = (stored_ids.get(slug) if isinstance(stored_ids, dict) else "") or ""
        if game_id and (not os.path.isfile(source) or os.path.getsize(source) < 1000):
            errors = []
            for url in [FACE_CDN % game_id,
                        "%s/api/assets/brawlers/%s" % (PYLA_BASE, slug)]:
                try:
                    payload = fetch(url, 20.0)
                    if len(payload) < 1000:
                        raise ValueError("the face is %d bytes" % len(payload))
                    with open(source, "wb") as fh:
                        fh.write(payload)
                    break
                except (OSError, ValueError, urllib.error.URLError) as error:
                    errors.append(str(error))
            else:
                missing_icons.append((slug, "; ".join(errors)))
                continue
        if not os.path.isfile(source):
            missing_icons.append((slug, "no face was downloaded"))
            continue
        try:
            image = Image.open(source).convert("RGBA")
        except (OSError, ValueError) as error:
            missing_icons.append((slug, str(error)))
            continue
        if image.size != (170, 170):
            image = image.resize((170, 170), Image.LANCZOS)
        # The Pyla fallback decodes to a palette PNG; every source face is
        # RGBA, which is the only mode Tk keeps the alpha of.
        image.save(source, "PNG")
        for size in SIZES:
            target = os.path.join(FACES, str(size), slug + ".png")
            small = image.resize((size, size), Image.LANCZOS)
            small.save(target, "PNG")
    if removed:
        print("removed %d stale faces" % removed)
    if missing_icons:
        print("%d faces could not be read:" % len(missing_icons), file=sys.stderr)
        for slug, error in missing_icons[:10]:
            print("  %s: %s" % (slug, error), file=sys.stderr)
        print("Check the network and that %s is reachable." % FACE_CDN, file=sys.stderr)
        return 1
    print("faces: %d brawlers at %s" % (len(roster), ", ".join(map(str, SIZES))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
