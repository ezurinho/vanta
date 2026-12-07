# Brawler portraits

The `*.png` faces are Brawl Stars character artwork © Supercell. They are used
only to identify brawlers inside VANTA's roster UI, not to redistribute the
game or its art.

## Every live brawler

There are **109** brawlers, and every one has a source face plus the four sizes
the Tk UI reads. The source is a 170x170 RGBA PNG; `26/`, `34/`, `38/` and `50/`
hold the Lanczos-resized copies, generated from that source.

Source: Brawlify's public CDN repository, which is MIT-licensed and free to use:
`https://raw.githubusercontent.com/Brawlify/CDN/master/brawlers/borderless/<brawler-id>.png`.
The game id for each brawler comes from BrawlAPI (`/v1/brawlers`). The one
brawler that API's cached list does not name yet, Thunder Frogs, uses its
released id `16000111`. The Pyla client's local endpoint
(`PYLA_BASE/api/assets/brawlers/<slug>`) is only a fallback: it serves the same
artwork.

## The real kit

`assets/roster.json` carries the facts a playstyle receives:

- the real safe, attack and super ranges in config pixels (60 px per tile), the
  projectile speeds and radii, the super type, the walls each attack ignores,
  the hold time and the move speed, from PylaAI's
  `cfg/brawlers_info.json` (CC BY-NC 4.0, used locally; not sold);
- the display name, class and rarity from BrawlAPI (`/v1/brawlers`).

The 36 brawlers VANTA already had keep their hand-written roles and traits, so
the mode picks stay stable; the 73 new ones derive their role from the class
and their 0..1 traits from the same kit. Thunder Frogs is the 109th: Legendary
Artillery, long range.

## Regenerate, never hand-edit

Do not edit a face or `assets/roster.json` by hand. From the project root:

```bash
python scripts/import_brawlers.py
```

The script downloads the facts, writes `assets/roster.json`, downloads any
missing face, converts every source to RGBA and rebuilds the four sizes. It
needs Pillow (the `test` extra) and a network connection; the Pyla client is
optional. Previous names with underscores (`el_primo`, `mr_p`) are gone: the
Pyla slugs (`elprimo`, `mrp`) are canonical, and `vanta/brawlers.py` resolves
the old ids as aliases.
