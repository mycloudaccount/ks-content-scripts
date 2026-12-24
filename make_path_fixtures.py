"""Writes the #164 path-family fixtures as .vox files, from the original tiles and nothing else.

  python make_path_fixtures.py SOURCE_DIR OUT_DIR

SOURCE_DIR holds the original minecraft_dirt_grass.vox, minecraft_dirt.vox and minecraft_stone.vox (for
example ks-content/platforms/magicavoxel). They are only read. OUT_DIR gets seven 10x10x10 models:

  minecraft_dirt_grass_path_start / _straight / _end
  minecraft_mossy_stone, minecraft_mossy_stone_path_start / _straight / _end

Rules (Morgan's art direction and Hazel's #164 review). MagicaVoxel axes: x left to right, y front (0) to
back (9), z up.
  - The grass cap is the set of green voxels in minecraft_dirt_grass.vox (the "cap mask").
  - Path: depth rows y = 2..7 (six voxels, centred; two grass rows each side). Straight runs x = 0..9,
    start x = 5..9 (opens right), end x = 0..4 (opens left), so the ends are square at x = 5 / x = 4.
  - Inside the path, each cap voxel takes the colour the plain soil tile (grass family: minecraft_dirt.vox)
    or the plain stone tile (mossy family: minecraft_stone.vox) has at the same coordinate. No new colours.
  - Sparse one-voxel irregularity: a few border voxels swap between cap and path, chosen by a fixed seed per
    tile. Never at x = 0 or x = 9 (joins between neighbouring tiles stay exact), never in the front (y = 0)
    or back (y = 9) slice (fronts and backs stay identical to the plain tile), and the square end column
    keeps its corners.
  - Mossy stone: minecraft_stone.vox, with every cap-mask voxel recoloured to the approved moss cap
    (#00dd00 -> 108/149/98, #00bb00 -> 88/126/80, #00aa00 -> 74/111/69, #008800 -> 63/99/60).
The script checks its own invariants and exits non-zero if any fails.
"""
import os
import random
import struct
import sys

SIZE = 10
GREENS = {(0x00, 0xDD, 0x00): (108, 149, 98), (0x00, 0xBB, 0x00): (88, 126, 80),
          (0x00, 0xAA, 0x00): (74, 111, 69), (0x00, 0x88, 0x00): (63, 99, 60)}
PATH_ROWS = range(2, 8)
SPANS = {"start": range(5, 10), "straight": range(0, 10), "end": range(0, 5)}
FAMILIES = {"minecraft_dirt_grass": "minecraft_dirt", "minecraft_mossy_stone": "minecraft_stone"}
SEEDS = {"start": 1641, "straight": 1642, "end": 1643}


def read_vox(path):
    """Returns {(x, y, z): (r, g, b)} for a single-model .vox, using its RGBA palette (or the default)."""
    data = open(path, "rb").read()
    if data[:4] != b"VOX ":
        raise ValueError(f"{path}: not a .vox file")
    size, voxels, palette = None, [], None
    offset = 8
    def walk(start, end):
        nonlocal size, voxels, palette
        o = start
        while o < end:
            kind = data[o:o + 4]
            n, m = struct.unpack_from("<ii", data, o + 4)
            body = o + 12
            if kind == b"MAIN":
                walk(body + n, body + n + m)
            elif kind == b"SIZE":
                size = struct.unpack_from("<iii", data, body)
            elif kind == b"XYZI":
                count = struct.unpack_from("<i", data, body)[0]
                voxels = [tuple(data[body + 4 + 4 * i: body + 8 + 4 * i]) for i in range(count)]
            elif kind == b"RGBA":
                palette = [tuple(data[body + 4 * i: body + 4 * i + 3]) for i in range(256)]
            o = body + n + m
    walk(offset, len(data))
    if size != (SIZE, SIZE, SIZE):
        raise ValueError(f"{path}: expected a 10x10x10 model, got {size}")
    if palette is None:
        raise ValueError(f"{path}: no RGBA palette chunk")
    return {(x, y, z): palette[i - 1] for x, y, z, i in voxels}


def write_vox(path, model):
    colours = sorted(set(model.values()))
    if len(colours) > 255:
        raise ValueError("too many colours")
    index = {c: i + 1 for i, c in enumerate(colours)}
    def chunk(kind, content, children=b""):
        return kind + struct.pack("<ii", len(content), len(children)) + content + children
    voxels = sorted(model)
    size = chunk(b"SIZE", struct.pack("<iii", SIZE, SIZE, SIZE))
    xyzi = chunk(b"XYZI", struct.pack("<i", len(voxels)) + b"".join(bytes((x, y, z, index[model[(x, y, z)]])) for x, y, z in voxels))
    palette = bytearray()
    for i in range(1, 257):
        r, g, b = colours[i - 1] if i - 1 < len(colours) else (0, 0, 0)
        palette.extend((r, g, b, 255))
    rgba = chunk(b"RGBA", bytes(palette))
    with open(path, "wb") as f:
        f.write(b"VOX " + struct.pack("<i", 150) + chunk(b"MAIN", b"", size + xyzi + rgba))


def path_mask(variant):
    """The (x, y) top-plan cells that are path, before irregularity."""
    return {(x, y) for x in SPANS[variant] for y in PATH_ROWS}


def irregular_mask(variant):
    """The path plan with sparse one-voxel irregularity on its borders, by a fixed seed."""
    rng = random.Random(SEEDS[variant])
    mask = path_mask(variant)
    # Interior columns only: not the join columns (x = 0 / 9) and not next to a square end, so corners stay
    # square.
    end_columns = {"start": {5, 6}, "end": {3, 4}, "straight": set()}[variant]
    xs = [x for x in SPANS[variant] if 1 <= x <= 8 and x not in end_columns]
    # Long borders: grass rows y = 1 / 8 next to path rows y = 2 / 7. One swap per border, at different x.
    used = set()
    for grass_y, path_y in ((1, 2), (8, 7)):
        x = rng.choice([c for c in xs if c not in used])
        used.add(x)
        if rng.random() < 0.5:
            mask.add((x, grass_y))   # soil pushes one voxel into the grass
        else:
            mask.discard((x, path_y))  # grass pushes one voxel into the path
    # Square end: one swap on the end column, inner rows only (corners stay square).
    if variant in ("start", "end"):
        end_x, outside_x = (5, 4) if variant == "start" else (4, 5)
        y = rng.choice([3, 4, 5, 6])
        if rng.random() < 0.5:
            mask.add((outside_x, y))
        else:
            mask.discard((end_x, y))
    return mask


def build(source_dir):
    grass = read_vox(os.path.join(source_dir, "minecraft_dirt_grass.vox"))
    under = {fam: read_vox(os.path.join(source_dir, base + ".vox")) for fam, base in FAMILIES.items()}
    cap = {p for p, c in grass.items() if c in GREENS}
    if len(grass) != SIZE ** 3 or any(len(m) != SIZE ** 3 for m in under.values()):
        raise ValueError("expected solid 10x10x10 source tiles")
    mossy = {p: (GREENS[grass[p]] if p in cap else c) for p, c in under["minecraft_mossy_stone"].items()}
    plains = {"minecraft_dirt_grass": grass, "minecraft_mossy_stone": mossy}
    out = {"minecraft_mossy_stone": mossy}
    masks = {}
    for family, plain in plains.items():
        for variant in SPANS:
            mask = irregular_mask(variant)
            masks[variant] = mask
            model = {p: (under[family][p] if p in cap and (p[0], p[1]) in mask else c) for p, c in plain.items()}
            out[f"{family}_path_{variant}"] = model
    return plains, out, masks, cap


def check(plains, out, masks, cap):
    problems = []
    for name, model in out.items():
        family = "minecraft_mossy_stone" if name.startswith("minecraft_mossy_stone") else "minecraft_dirt_grass"
        plain = plains[family]
        if set(model) != set(plain):
            problems.append(f"{name}: voxel set differs from the plain tile")
        for y in (0, SIZE - 1):
            if any(model[(x, y, z)] != plain[(x, y, z)] for x in range(SIZE) for z in range(SIZE)):
                problems.append(f"{name}: slice y={y} differs from the plain tile")
        if "_path_" in name:
            variant = name.rsplit("_", 1)[1]
            for x in (0, SIZE - 1):
                expected = {y for y in PATH_ROWS} if x in SPANS[variant] else set()
                got = {y for y in range(SIZE) if (x, y) in masks[variant]}
                if got != expected:
                    problems.append(f"{name}: join column x={x} has path rows {sorted(got)}, expected {sorted(expected)}")
            allowed = set(plain.values()) | set(out_colours_for(family))
            if not set(model.values()) <= allowed:
                problems.append(f"{name}: uses colours outside the original palettes")
    return problems


def out_colours_for(family):
    if family == "minecraft_dirt_grass":
        return [(0x88, 0, 0), (0x77, 0, 0), (0x55, 0, 0)]
    return [(0x77, 0x77, 0x77), (0x55, 0x55, 0x55), (0x44, 0x44, 0x44)]


def plan(model):
    """Top-down plan of the top layer, back row first: P = path colour, G = cap colour."""
    rows = []
    for y in range(SIZE - 1, -1, -1):
        row = ""
        for x in range(SIZE):
            c = model[(x, y, SIZE - 1)]
            row += "G" if c in GREENS or c in GREENS.values() else "P"
        rows.append(row)
    return rows


def main(source_dir, out_dir):
    plains, out, masks, cap = build(source_dir)
    problems = check(plains, out, masks, cap)
    if problems:
        for p in problems:
            print("FAIL:", p)
        raise SystemExit(1)
    os.makedirs(out_dir, exist_ok=True)
    for name, model in out.items():
        write_vox(os.path.join(out_dir, name + ".vox"), model)
        colours = sorted(set(model.values()))
        print(f"wrote {name}.vox: {len(model)} voxels, {len(colours)} colours")
    for variant in SPANS:
        print(f"top plan, {variant} (back row first):")
        for row in plan(out[f"minecraft_dirt_grass_path_{variant}"]):
            print("   ", row)
    print(f"cap mask: {len(cap)} voxels; checks passed (voxel sets, front/back slices, x=0/x=9 joins, palettes)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
