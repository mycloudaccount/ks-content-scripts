"""Validates a tiles bundle zip (#158): manifest v1/v2, references, image format, and v1 compatibility.

  python validate_tile_bundle.py tiles_bundle.zip [--reference REF.json] [--size 256] [--require-faces top,bottom]

Checks, all deterministic (the JSON report is sorted; exit code 0 = valid):
  - tiles.json exists and parses; "version" is an integer; it is 2 exactly when some tile has "faces"
  - every tile has an id, a non-empty "images" map of side views, and "variants" equal to its keys in order
  - "images" never holds "top" or "bottom" (those are faces, never views or animation frames)
  - "faces" holds only "top"/"bottom"; each is a file name, or (reserved for #157) a list with one file per
    side view in "variants" order, allowed only on tiles with properties.editorAnimated
  - every referenced file is in the zip; each image is a PNG of SIZE x SIZE, 8-bit RGBA
  - with --reference (a v1 tiles.json): every reference tile is present with identical id, images, variants,
    uiColor, phaserColor, properties and metadata (adding faces must not change anything else)
  - with --require-faces: every tile has those faces
"""
import argparse
import json
import sys
import zipfile

from png_lite import read_header, read_rgba

FACE_NAMES = ("top", "bottom")
SAME_FIELDS = ("images", "variants", "uiColor", "phaserColor", "properties", "metadata")


def check(bundle_path, reference_path=None, size=256, require_faces=()):
    problems, notes = [], {}
    with zipfile.ZipFile(bundle_path) as zf:
        names = {name.rsplit("/", 1)[-1]: name for name in zf.namelist()}
        if "tiles.json" not in names:
            return ["tiles.json is missing"], notes
        manifest = json.loads(zf.read(names["tiles.json"]).decode("utf-8"))
        version = manifest.get("version")
        tiles = manifest.get("tiles")
        if not isinstance(version, int):
            problems.append("version is not an integer")
        if not isinstance(tiles, list):
            return problems + ["tiles is not a list"], notes
        has_faces = any(isinstance(t, dict) and t.get("faces") for t in tiles)
        if isinstance(version, int) and (version >= 2) != has_faces:
            problems.append(f"version {version} but faces {'present' if has_faces else 'absent'}")
        alpha = {}
        for tile in tiles:
            tid = tile.get("id") if isinstance(tile, dict) else None
            if not isinstance(tid, str) or not tid:
                problems.append("a tile has no id")
                continue
            images = tile.get("images")
            if not isinstance(images, dict) or not images:
                problems.append(f"{tid}: images is empty or not a map")
                continue
            for face in FACE_NAMES:
                if face in images:
                    problems.append(f"{tid}: images holds '{face}' (a face, not a side view)")
            if tile.get("variants") != list(images.keys()):
                problems.append(f"{tid}: variants {tile.get('variants')} differ from the image keys {list(images.keys())}")
            files = list(images.values())
            faces = tile.get("faces", {})
            if not isinstance(faces, dict):
                problems.append(f"{tid}: faces is not a map")
                faces = {}
            for face, source in faces.items():
                if face not in FACE_NAMES:
                    problems.append(f"{tid}: unknown face '{face}'")
                elif isinstance(source, str) and source:
                    files.append(source)
                elif isinstance(source, list):
                    animated = (tile.get("properties") or {}).get("editorAnimated") is True
                    if not animated:
                        problems.append(f"{tid}: faces.{face} is a frame list but the tile isn't animated")
                    elif len(source) != len(images) or not all(isinstance(s, str) and s for s in source):
                        problems.append(f"{tid}: faces.{face} needs one file per side view ({len(images)})")
                    else:
                        files.extend(source)
                else:
                    problems.append(f"{tid}: faces.{face} is not a file name")
            for face in require_faces:
                if face not in faces:
                    problems.append(f"{tid}: missing required face '{face}'")
            for file_name in files:
                if file_name not in names:
                    problems.append(f"{tid}: {file_name} is not in the bundle")
                    continue
                data = zf.read(names[file_name])
                try:
                    width, height, depth, colour, _interlace = read_header(data)
                except ValueError as error:
                    problems.append(f"{tid}: {file_name}: {error}")
                    continue
                if (width, height) != (size, size) or depth != 8 or colour != 6:
                    problems.append(f"{tid}: {file_name} is {width}x{height}, depth {depth}, colour type {colour} (want {size}x{size} 8-bit RGBA)")
                    continue
                _w, _h, rows = read_rgba(data)
                alpha[file_name] = min(px[3] for row in rows for px in row)
        notes["minAlpha"] = dict(sorted(alpha.items()))
        notes["tiles"] = sorted(t.get("id") for t in tiles if isinstance(t, dict))
        notes["version"] = version
        if reference_path:
            reference = json.load(open(reference_path, encoding="utf-8"))
            by_id = {t.get("id"): t for t in tiles if isinstance(t, dict)}
            for ref in reference.get("tiles", []):
                got = by_id.get(ref.get("id"))
                if got is None:
                    problems.append(f"{ref.get('id')}: in the reference but not in the bundle")
                    continue
                for field in SAME_FIELDS:
                    if ref.get(field) != got.get(field):
                        problems.append(f"{ref.get('id')}: {field} differs from the reference")
    return problems, notes


def main(argv):
    parser = argparse.ArgumentParser(description="Validate a tiles bundle zip (#158).")
    parser.add_argument("bundle")
    parser.add_argument("--reference")
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--require-faces", default="")
    args = parser.parse_args(argv[1:])
    required = tuple(f for f in args.require_faces.split(",") if f)
    problems, notes = check(args.bundle, args.reference, args.size, required)
    print(json.dumps({"valid": not problems, "problems": sorted(problems), "notes": notes}, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
