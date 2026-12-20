# Credits

VANTA is its own project. Its vision, aim and game-loop design were inspired
by the work of the people below, and this page says thank you.

## PylaAI

- Project: PylaAI (https://github.com/PylaAI/PylaAI), the original screen-only
  Brawl Stars bot. Open versions are published under **CC BY-NC 4.0**
  (Attribution-NonCommercial 4.0). No selling, and credit must stay.
- What VANTA takes from it: the idea of a script-driven playstyle document
  (`.pyla` files), the ONNX vision pipeline (YOLO boxes for entities, terrain
  and projectiles, then a world model), predictive aim that leads the target
  body, and a game loop built on scrcpy plus ADB.
- VANTA writes its own code against these ideas. It is not a fork of PylaAI
  and does not copy PylaAI source files into this repository.

## sonREvenge / Alyp

- Thanks to sonREvenge for Alyp: arena navigation, dodge and combat ideas
  that show what a screen-only bot can do.

## nyavke / VvokAI

- Thanks to nyavke for VvokAI: the separate projectile class, the dodge
  solver and the per-enemy weapon models that guided VANTA's combat design.

## Licence of the ideas

- Upstream PylaAI open code is CC BY-NC 4.0. This repository keeps that
  attribution and never sells a copy of upstream code.
- VANTA's own code is MIT (see `LICENSE`).
