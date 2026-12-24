"""Builds a local #164 tile bundle: an existing six-face bundle plus the seven path-family tiles.

  python build_path_bundle.py BASE_BUNDLE.zip RENDER_DIR FIXTURE_VOX_DIR SOURCE_VOX_DIR OUT.zip [--fallback]

BASE_BUNDLE.zip  the six-face bundle with the original six tiles (left unchanged, except that
                 minecraft_dirt_grass gains its family properties)
RENDER_DIR       tile_render.py output for the fixtures (their tiles.json, PNGs and OBJs)
FIXTURE_VOX_DIR  make_path_fixtures.py output
SOURCE_VOX_DIR   the original .vox files (for minecraft_dirt_grass)

Where a path tile's outer voxel slice for a face is identical to its plain tile's, the manifest points at the
plain tile's picture instead of a new render. A path's front, back and bottom (and the side its path doesn't
reach) are then the plain tile's own files, so they look exactly the same by construction. Grass paths use the
original minecraft_dirt_grass pictures; mossy paths use minecraft_mossy_stone's. Local use only: this never
uploads anything.

--fallback builds the ID-preserving rollback bundle: the same 13 IDs and the same properties (family metadata
included), but every new tile shows its plain tile's pictures and model (grass paths: minecraft_dirt_grass;
mossy stone and its paths: minecraft_stone). Bricks already placed with the new IDs keep rendering, as their
plain tile, and nothing new is drawn. The original six are byte-for-byte the base bundle's either way.

Zip entries get a fixed timestamp and order, so the same inputs always give the same bytes (and hashes).
"""
import io
import json
import os
import sys
import zipfile

from make_path_fixtures import read_vox

SIZE = 10
# A fixed entry timestamp (zip's earliest), so rebuilding gives identical bytes.
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
NEW_TILES = [
    "minecraft_mossy_stone",
    "minecraft_dirt_grass_path_start", "minecraft_dirt_grass_path_straight", "minecraft_dirt_grass_path_end",
    "minecraft_mossy_stone_path_start", "minecraft_mossy_stone_path_straight", "minecraft_mossy_stone_path_end",
]
# The outer voxel slice each picture shows (MagicaVoxel axes: x right, y front to back, z up).
SLICES = {
    "front": lambda i, j: (i, 0, j), "back": lambda i, j: (i, SIZE - 1, j),
    "left": lambda i, j: (0, i, j), "right": lambda i, j: (SIZE - 1, i, j),
    "bottom": lambda i, j: (i, j, 0), "top": lambda i, j: (i, j, SIZE - 1),
}
FAMILY_PROPS = {"family": "grass_dirt", "familyLabel": "Grass and Dirt", "familyVariant": "plain"}


def same_slice(a, b, face):
    return all(a.get(SLICES[face](i, j)) == b.get(SLICES[face](i, j)) for i in range(SIZE) for j in range(SIZE))


def fallback_of(tile_id):
    """The tile whose pictures and model a new tile shows in the fallback bundle."""
    return "minecraft_dirt_grass" if tile_id.startswith("minecraft_dirt_grass_path_") else "minecraft_stone"


def plain_of(tile_id):
    if tile_id.startswith("minecraft_dirt_grass_path_"):
        return "minecraft_dirt_grass"
    if tile_id.startswith("minecraft_mossy_stone_path_"):
        return "minecraft_mossy_stone"
    return None


def picture(entry, face):
    return entry["images"][face] if face in entry["images"] else entry["faces"][face]


def set_picture(entry, face, name):
    if face in entry["images"]:
        entry["images"][face] = name
    else:
        entry["faces"][face] = name


def main(base_zip, render_dir, fixture_dir, source_dir, out_zip, fallback=False):
    with zipfile.ZipFile(base_zip) as z:
        base_files = {n: z.read(n) for n in z.namelist()}
    manifest_name = next(n for n in base_files if n.endswith("tiles.json"))
    manifest = json.loads(base_files[manifest_name])
    base_ids = [t["id"] for t in manifest["tiles"]]
    if any(t in base_ids for t in NEW_TILES):
        raise SystemExit("the base bundle already has #164 tiles")
    rendered = {t["id"]: t for t in json.load(open(os.path.join(render_dir, "tiles.json"), encoding="utf-8"))["tiles"]}
    models = {t: read_vox(os.path.join(fixture_dir, t + ".vox")) for t in NEW_TILES}
    models["minecraft_dirt_grass"] = read_vox(os.path.join(source_dir, "minecraft_dirt_grass.vox"))

    for tile in manifest["tiles"]:
        if tile["id"] == "minecraft_dirt_grass":
            tile.setdefault("properties", {}).update(FAMILY_PROPS)
    entries = {t["id"]: t for t in manifest["tiles"]}
    files = dict(base_files)
    for tile_id in NEW_TILES:
        entry = json.loads(json.dumps(rendered[tile_id]))
        if fallback:
            source = entries[fallback_of(tile_id)]
            for face in SLICES:
                set_picture(entry, face, picture(source, face))
            entry["metadata"]["sourceModel"] = source["metadata"]["sourceModel"]
            manifest["tiles"].append(entry)
            entries[tile_id] = entry
            print(f"{tile_id}: fallback, shows {fallback_of(tile_id)}'s pictures and model")
            continue
        plain = plain_of(tile_id)
        reused = []
        for face in SLICES:
            own = picture(entry, face)
            if plain and same_slice(models[tile_id], models[plain], face):
                set_picture(entry, face, picture(entries[plain], face))
                reused.append(face)
            else:
                files[own] = open(os.path.join(render_dir, own), "rb").read()
        obj = entry["metadata"]["sourceModel"]
        loose = os.path.join(render_dir, obj)
        if os.path.exists(loose):
            files[obj] = open(loose, "rb").read()
        else:  # tile_render.py keeps the OBJs only in its bundle zip
            with zipfile.ZipFile(os.path.join(render_dir, "tiles_bundle.zip")) as z:
                files[obj] = z.read(next(n for n in z.namelist() if n.endswith(obj)))
        manifest["tiles"].append(entry)
        entries[tile_id] = entry
        print(f"{tile_id}: reuses {plain}'s {', '.join(reused) or 'nothing'}" if plain else f"{tile_id}: all faces rendered")
    manifest["version"] = 2
    files[manifest_name] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files, key=lambda n: (n != manifest_name, n)):
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, files[name], compresslevel=9)
    print(f"wrote {out_zip}: {len(manifest['tiles'])} tiles, {len(files)} files")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--fallback"]
    if len(args) != 5:
        raise SystemExit(__doc__)
    main(*args, fallback="--fallback" in sys.argv[1:])
