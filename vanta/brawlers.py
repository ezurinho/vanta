"""Who can play, and what each one is good at.

The roster is data: a role, a reach and a handful of 0..1 traits. A mode is a
set of weights over the same traits, so the recommendation is a dot product and
the card can explain itself with the numbers that produced it. Nothing here
looks at the screen; that is the picker's job.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .defaults import BULL
from .modes import get as get_mode

ROLE_LABEL = {
    "tank": "Tank",
    "damage": "Damage",
    "sniper": "Sniper",
    "thrower": "Thrower",
    "assassin": "Assassin",
    "support": "Support",
}

# One colour per role, used by the tiles and the match bars.
ROLE_COLOR = {
    "tank": "#E0A15C",
    "damage": "#E3C46B",
    "sniper": "#7FA9FF",
    "thrower": "#B98CFF",
    "assassin": "#F2764A",
    "support": "#63D69B",
}

REACH_LABEL = {"short": "close range", "mid": "mid range", "long": "long range"}

TRAIT_LABEL = {
    "tank": "front line",
    "dps": "damage",
    "burst": "burst",
    "range": "range",
    "mobility": "mobility",
    "control": "control",
    "sustain": "sustain",
    "heal": "heals",
    "splash": "splash",
    "wall_break": "breaks walls",
    "summon": "summons",
    "stealth": "stealth",
}


@dataclass(frozen=True)
class Brawler:
    id: str
    name: str
    role: str
    reach: str
    traits: dict = field(default_factory=dict)

    def trait(self, name: str) -> float:
        return float(self.traits.get(name, 0.0))

    @property
    def initials(self) -> str:
        parts = self.name.replace(".", " ").split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        return self.name[:2].upper()


def _b(brawler_id, name, role, reach, **traits):
    return Brawler(brawler_id, name, role, reach, traits)


# Six per role: the grid is 6 x 6 and every mode has someone to answer with.
ROSTER = (
    _b("bull", "Bull", "tank", "short", tank=0.95, burst=0.80, mobility=0.45, wall_break=0.30),
    _b("el_primo", "El Primo", "tank", "short", tank=0.90, mobility=0.85, burst=0.60),
    _b("rosa", "Rosa", "tank", "short", tank=1.00, sustain=0.80, control=0.30),
    _b("darryl", "Darryl", "tank", "short", tank=0.85, mobility=0.80, burst=0.75),
    _b("frank", "Frank", "tank", "mid", tank=1.00, control=0.70, burst=0.45),
    _b("bibi", "Bibi", "tank", "short", tank=0.80, mobility=0.70, control=0.45),

    _b("shelly", "Shelly", "damage", "short", burst=0.90, tank=0.45, control=0.35),
    _b("colt", "Colt", "damage", "long", dps=0.95, range=0.80, wall_break=0.55),
    _b("nita", "Nita", "damage", "mid", dps=0.80, summon=0.75, sustain=0.30),
    _b("jessie", "Jessie", "damage", "mid", dps=0.75, control=0.60, summon=0.65, range=0.50),
    _b("penny", "Penny", "damage", "mid", dps=0.70, control=0.65, range=0.60),
    _b("carl", "Carl", "damage", "mid", dps=0.85, mobility=0.50, range=0.50),

    _b("piper", "Piper", "sniper", "long", range=1.00, burst=0.90, mobility=0.30),
    _b("brock", "Brock", "sniper", "long", range=0.90, burst=0.90, wall_break=0.75),
    _b("belle", "Belle", "sniper", "long", range=0.95, burst=0.70, control=0.50),
    _b("mandy", "Mandy", "sniper", "long", range=1.00, burst=0.95),
    _b("bea", "Bea", "sniper", "long", range=0.90, burst=1.00),
    _b("nani", "Nani", "sniper", "long", range=0.85, burst=0.85),

    _b("barley", "Barley", "thrower", "mid", control=0.80, splash=0.90, range=0.70),
    _b("dynamike", "Dynamike", "thrower", "mid", splash=0.85, burst=0.80, wall_break=0.70),
    _b("tick", "Tick", "thrower", "mid", control=0.80, splash=0.80, range=0.65),
    _b("sprout", "Sprout", "thrower", "long", control=0.85, wall_break=0.60, range=0.70),
    _b("grom", "Grom", "thrower", "long", splash=0.80, range=0.75, control=0.50),
    _b("mr_p", "Mr. P", "thrower", "long", control=0.90, summon=0.80, range=0.65),

    _b("leon", "Leon", "assassin", "mid", mobility=0.90, burst=0.80, stealth=0.90),
    _b("edgar", "Edgar", "assassin", "short", mobility=0.95, burst=0.85, sustain=0.50),
    _b("buzz", "Buzz", "assassin", "short", mobility=0.90, control=0.60, burst=0.70),
    _b("stu", "Stu", "assassin", "mid", mobility=1.00, burst=0.70),
    _b("crow", "Crow", "assassin", "mid", mobility=0.90, control=0.50, range=0.60),
    _b("mortis", "Mortis", "assassin", "short", mobility=0.95, burst=0.80, sustain=0.40),

    _b("poco", "Poco", "support", "mid", heal=0.90, sustain=0.75, control=0.30, range=0.40),
    _b("pam", "Pam", "support", "mid", heal=0.80, sustain=0.90, control=0.40, range=0.50),
    _b("gene", "Gene", "support", "mid", control=0.90, burst=0.50, range=0.60),
    _b("tara", "Tara", "support", "mid", control=0.85, burst=0.60, sustain=0.30),
    _b("emz", "Emz", "support", "mid", control=0.90, sustain=0.50, splash=0.50),
    _b("sandy", "Sandy", "support", "mid", control=0.80, sustain=0.55, mobility=0.50),
)

BY_ID = {b.id: b for b in ROSTER}

# The win condition decides what matters. A mode that is not listed falls back
# to its objective, so new modes still get a sensible answer.
MODE_NEEDS = {
    "gem_grab": {"control": 1.0, "sustain": 0.7, "range": 0.6, "dps": 0.6,
                 "mobility": 0.4, "heal": 0.3},
    "gem_grab_5v5": {"control": 1.0, "sustain": 0.7, "range": 0.6, "dps": 0.6,
                     "mobility": 0.4, "splash": 0.3, "heal": 0.2},
    "brawl_ball": {"tank": 1.0, "mobility": 0.9, "burst": 0.7, "wall_break": 0.4,
                   "sustain": 0.4},
    "heist": {"dps": 1.0, "wall_break": 0.7, "burst": 0.7, "range": 0.5, "tank": 0.4,
              "summon": 0.3},
    "bounty": {"range": 1.0, "burst": 0.8, "mobility": 0.5, "control": 0.3},
    "knockout": {"range": 0.9, "burst": 0.9, "control": 0.5, "mobility": 0.5},
    "hot_zone": {"control": 0.9, "sustain": 0.9, "tank": 0.8, "splash": 0.6,
                 "heal": 0.4},
    "wipeout": {"dps": 1.0, "burst": 0.8, "mobility": 0.6, "range": 0.5},
    "showdown_solo": {"sustain": 0.8, "mobility": 0.8, "burst": 0.6, "range": 0.4,
                      "stealth": 0.4},
    "showdown_duo": {"sustain": 0.7, "mobility": 0.7, "dps": 0.6, "burst": 0.5,
                     "stealth": 0.3},
    "showdown_trio": {"sustain": 0.7, "mobility": 0.7, "dps": 0.6, "burst": 0.5,
                      "control": 0.3, "stealth": 0.2},
    "duels": {"burst": 0.9, "range": 0.7, "mobility": 0.6, "sustain": 0.5},
    "basket_brawl": {"mobility": 0.9, "tank": 0.7, "burst": 0.5, "control": 0.4},
    "volley_brawl": {"mobility": 0.8, "control": 0.6, "range": 0.5},
    "hold_the_trophy": {"mobility": 0.9, "tank": 0.7, "sustain": 0.6},
    "spirit_wars": {"dps": 0.9, "sustain": 0.6, "burst": 0.6, "heal": 0.5},
    "robo_rumble": {"splash": 0.8, "dps": 0.8, "sustain": 0.6, "summon": 0.5},
    "boss_fight": {"dps": 1.0, "sustain": 0.7, "burst": 0.6, "summon": 0.4},
    "big_game": {"range": 0.8, "mobility": 0.8, "sustain": 0.6},
    "takedown": {"dps": 1.0, "range": 0.7, "burst": 0.7},
}

OBJECTIVE_NEEDS = {
    "gems": MODE_NEEDS["gem_grab"],
    "ball": MODE_NEEDS["brawl_ball"],
    "safe": MODE_NEEDS["heist"],
    "stars": MODE_NEEDS["bounty"],
    "zone": MODE_NEEDS["hot_zone"],
    "survive": MODE_NEEDS["showdown_solo"],
    "score": MODE_NEEDS["basket_brawl"],
    "boss": MODE_NEEDS["boss_fight"],
}

def needs_for(mode_id: str) -> dict:
    """The mode's weights, or the weights of its win condition as a fallback."""
    needs = MODE_NEEDS.get(mode_id)
    if needs:
        return needs
    mode = get_mode(mode_id)
    return OBJECTIVE_NEEDS.get(mode.objective) or MODE_NEEDS["brawl_ball"]


def fit_score(brawler: Brawler, mode_id: str) -> float:
    """0..1: share of the mode's weighted needs this brawler covers."""
    needs = needs_for(mode_id)
    total = sum(needs.values()) or 1.0
    return sum(weight * brawler.trait(trait) for trait, weight in needs.items()) / total


# The simulator still runs on one kit, but the range now follows the pick, so
# a long-range brawler really does engage from further away. The playstyle
# reads get_brawler_range(), so this is not cosmetic.
KITS = {
    "short": dict(BULL),
    "mid": {**BULL, "safe_range": 260, "attack_range": 420,
            "attack_projectile_speed": 470.0},
    "long": {**BULL, "safe_range": 330, "attack_range": 520,
             "attack_projectile_speed": 560.0},
}


def known(brawler_id: str) -> bool:
    """True for a kit in the roster. `kit_for` answers the short kit for
    anything else, so a typo would be measured as Bull."""
    return str(brawler_id).lower() in BY_ID


def kit_for(brawler_id: str) -> dict:
    brawler = BY_ID.get(str(brawler_id).lower())
    return dict(KITS.get(brawler.reach if brawler else "short", KITS["short"]))
