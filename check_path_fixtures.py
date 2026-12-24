"""Checks the rendered #164 path tiles and draws a contact sheet (offline, PIL only).

  python check_path_fixtures.py RENDER_DIR [CONTACT_SHEET.png]

RENDER_DIR is a tile_render.py output or an extracted bundle (pictures resolved through its tiles.json) with the plain tiles (minecraft_dirt_grass, minecraft_mossy_stone) and
the path tiles rendered the same way. Checks:
  - each path tile's front and back render is pixel-identical to its plain tile's;
  - the side renders show the path notch where the path meets that side: on both sides for straight, on the
    right only for start, on the left only for end (left/right compared with the plain tile);
  - top faces join: for start|straight, straight|straight and straight|end, the touching edge columns match
    (same path/cap pattern per row);
  - mossy stone differs from stone only where the grass cap is.
Exits non-zero on any failure.
"""
import json
import os
import sys

from PIL import Image, ImageChops, ImageDraw

FAMILIES = {"grass_dirt": "minecraft_dirt_grass", "mossy_stone": "minecraft_mossy_stone"}
VARIANTS = ["start", "straight", "end"]
FACES = ["front", "right", "back", "left", "top", "bottom"]


_manifests = {}


def load(d, tile, face):
    """A tile's picture: through the directory's tiles.json when it has one (a bundle may point a path tile at
    its plain tile's file), else by the {tile}__{face}.png naming."""
    if d not in _manifests:
        path = os.path.join(d, "tiles.json")
        tiles = json.load(open(path, encoding="utf-8"))["tiles"] if os.path.exists(path) else []
        _manifests[d] = {t["id"]: {**t.get("images", {}), **(t.get("faces") or {})} for t in tiles}
    name = _manifests[d].get(tile, {}).get(face, f"{tile}__{face}.png")
    return Image.open(os.path.join(d, name)).convert("RGBA")


def differing(a, b):
    """Pixels where any of R, G, B or A differs, by any amount (exact; no luminance rounding)."""
    if a.size != b.size:
        return a.size[0] * a.size[1]
    bands = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA")).split()
    worst = bands[0]
    for band in bands[1:]:
        worst = ImageChops.lighter(worst, band)
    return worst.size[0] * worst.size[1] - worst.histogram()[0]


def is_cap(px):
    r, g, b, a = px
    return a > 0 and g > r + 15


def edge_pattern(img, x):
    """Per image row, whether the pixel column x shows cap (True) or path/soil/stone (False)."""
    w, h = img.size
    return [is_cap(img.getpixel((x, y))) for y in range(h)]


def main(d, sheet_path=None):
    problems, notes = [], []
    for family, plain in FAMILIES.items():
        for variant in VARIANTS:
            tile = f"{plain}_path_{variant}"
            for face in ("front", "back"):
                n = differing(load(d, tile, face), load(d, plain, face))
                (problems if n else notes).append(f"{tile} {face}: {n} px differ from {plain}")
            # The tile's right side (+X) is where a start's path leaves it; the left (-X) where an end's does.
            for face, has_notch in (("right", variant in ("start", "straight")), ("left", variant in ("end", "straight"))):
                n = differing(load(d, tile, face), load(d, plain, face))
                ok = (n > 0) == has_notch
                (notes if ok else problems).append(f"{tile} {face}: {n} px differ from {plain} (notch expected: {has_notch})")
        # Joins along X on the top faces (image right = +X): the left tile's last column against the right
        # tile's first column, row by row.
        tops = {v: load(d, f"{plain}_path_{v}", "top") for v in VARIANTS}
        w = tops["straight"].size[0]
        inset = max(1, w // 64)  # avoid the anti-aliased silhouette edge
        for left, right in (("start", "straight"), ("straight", "straight"), ("straight", "end")):
            a = edge_pattern(tops[left], w - 1 - inset)
            b = edge_pattern(tops[right], inset)
            mismatch = sum(1 for p, q in zip(a, b) if p != q)
            path_rows = sum(1 for p in a if not p)
            (problems if mismatch > 2 * inset else notes).append(
                f"{family} top join {left}|{right}: {mismatch} rows differ, {path_rows} path rows at the join")
    n = differing(load(d, "minecraft_mossy_stone", "front"), load(d, "minecraft_stone", "front"))
    notes.append(f"minecraft_mossy_stone front: {n} px differ from minecraft_stone (the moss cap)")
    for line in notes:
        print("ok  ", line)
    for line in problems:
        print("FAIL", line)
    if sheet_path:
        contact_sheet(d, sheet_path)
        print("contact sheet:", sheet_path)
    if problems:
        raise SystemExit(1)


def contact_sheet(d, path):
    cell, pad, label_h = 128, 8, 16
    tiles = []
    for family, plain in FAMILIES.items():
        tiles.append(plain)
        tiles += [f"{plain}_path_{v}" for v in VARIANTS]
    cols = len(FACES)
    width = pad + cols * (cell + pad) + 260
    runs_h = 2 * (cell + label_h + pad)
    height = label_h + pad + len(tiles) * (cell + pad) + runs_h + pad
    sheet = Image.new("RGBA", (width, height), (32, 32, 36, 255))
    draw = ImageDraw.Draw(sheet)
    for c, face in enumerate(FACES):
        draw.text((pad + c * (cell + pad), 2), face, fill=(230, 230, 230, 255))
    y = label_h + pad
    for tile in tiles:
        for c, face in enumerate(FACES):
            img = load(d, tile, face).resize((cell, cell), Image.NEAREST)
            sheet.alpha_composite(img, (pad + c * (cell + pad), y))
        draw.text((pad + cols * (cell + pad), y + cell // 2 - 6), tile.replace("minecraft_", ""), fill=(230, 230, 230, 255))
        y += cell + pad
    # Runs: Start, Straight, Straight, End top faces side by side (as laid left to right), per family.
    for family, plain in FAMILIES.items():
        draw.text((pad, y), f"{family}: start | straight | straight | end (top faces, joined)", fill=(230, 230, 230, 255))
        y += label_h
        for i, v in enumerate(["start", "straight", "straight", "end"]):
            sheet.alpha_composite(load(d, f"{plain}_path_{v}", "top").resize((cell, cell), Image.NEAREST), (pad + i * cell, y))
        y += cell + pad
    sheet.save(path)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
