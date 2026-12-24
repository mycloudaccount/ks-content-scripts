"""Validates a tiles bundle zip (#158): manifest v1/v2, references, image format, and v1 compatibility.

  python validate_tile_bundle.py tiles_bundle.zip [--reference REF.json] [--size 256] [--require-faces top,bottom]

Checks, all deterministic (the JSON report is sorted; exit code 0 = valid):
  - the zip has exactly one tiles.json and no two entries share a file name (clients look files up by name,
    so a duplicate would silently win)
  - "version" is the integer 1 or 2, and it is 2 exactly when some tile has "faces"
  - tiles is a list of objects with unique, non-empty ids
  - every tile has a non-empty "images" map of side views, and "variants" equal to its keys in order
  - "images" never holds "top" or "bottom" (those are faces, never views or animation frames)
  - "faces" holds only "top"/"bottom"; each is a file name, or (reserved for #157) a list with one file per
    side view in "variants" order, allowed only on tiles with properties.editorAnimated
  - every reference is a plain file name (a non-empty string, not absolute, no "..") present in the zip;
    each image is a PNG of SIZE x SIZE, 8-bit RGBA
  - with --reference (a v1 tiles.json): every reference tile is present with identical id, images, variants,
    uiColor, phaserColor, properties and metadata (adding faces must not change anything else)
  - with --require-faces: every tile has those faces
"""
import argparse
import json
import posixpath
import sys
import zipfile

from png_lite import read_header, read_rgba

FACE_NAMES = ("top", "bottom")
SAME_FIELDS = ("images", "variants", "uiColor", "phaserColor", "metadata")
# A reference tile's properties must all stay as they were; new keys may be added (#164 family metadata).


def reference_problem(value):
    """Why a manifest file reference is malformed, or None."""
    if not isinstance(value, str) or not value.strip():
        return "is not a file name"
    normal = value.replace("\\", "/")
    if normal.startswith("/") or (len(normal) > 1 and normal[1] == ":"):
        return "is an absolute path"
    if ".." in normal.split("/"):
        return "goes outside the bundle (..)"
    return None


def check(bundle_path, reference_path=None, size=256, require_faces=()):
    problems, notes = [], {}
    with zipfile.ZipFile(bundle_path) as zf:
        by_name = {}
        for path in zf.namelist():
            if path.endswith("/"):
                continue
            by_name.setdefault(posixpath.basename(path.replace("\\", "/")), []).append(path)
        for name, paths in sorted(by_name.items()):
            if len(paths) > 1:
                problems.append(f"ambiguous file name {name} in the zip: {sorted(paths)}")
        if "tiles.json" not in by_name:
            return problems + ["tiles.json is missing"], notes
        if len(by_name["tiles.json"]) > 1:
            return problems, notes
        try:
            manifest = json.loads(zf.read(by_name["tiles.json"][0]).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            return problems + [f"tiles.json does not parse: {error}"], notes
        if not isinstance(manifest, dict):
            return problems + ["tiles.json is not an object"], notes
        version = manifest.get("version")
        tiles = manifest.get("tiles")
        if type(version) is not int or version not in (1, 2):
            problems.append(f"version {version!r} is not 1 or 2")
        if not isinstance(tiles, list):
            return problems + ["tiles is not a list"], notes
        has_faces = any(isinstance(t, dict) and t.get("faces") for t in tiles)
        if type(version) is int and version in (1, 2) and (version == 2) != has_faces:
            problems.append(f"version {version} but faces {'present' if has_faces else 'absent'}")
        seen_ids, alpha = set(), {}
        for position, tile in enumerate(tiles):
            if not isinstance(tile, dict):
                problems.append(f"tile #{position} is not an object")
                continue
            tid = tile.get("id")
            if not isinstance(tid, str) or not tid.strip():
                problems.append(f"tile #{position} has no id")
                continue
            if tid in seen_ids:
                problems.append(f"{tid}: duplicate tile id")
            seen_ids.add(tid)
            images = tile.get("images")
            if not isinstance(images, dict) or not images:
                problems.append(f"{tid}: images is empty or not a map")
                continue
            for face in FACE_NAMES:
                if face in images:
                    problems.append(f"{tid}: images holds '{face}' (a face, not a side view)")
            if tile.get("variants") != list(images.keys()):
                problems.append(f"{tid}: variants {tile.get('variants')} differ from the image keys {list(images.keys())}")
            refs = [(f"images.{view}", value) for view, value in images.items()]
            faces = tile.get("faces", {})
            if not isinstance(faces, dict):
                problems.append(f"{tid}: faces is not a map")
                faces = {}
            for face, source in faces.items():
                if face not in FACE_NAMES:
                    problems.append(f"{tid}: unknown face '{face}'")
                elif isinstance(source, list):
                    animated = (tile.get("properties") or {}).get("editorAnimated") is True
                    if not animated:
                        problems.append(f"{tid}: faces.{face} is a frame list but the tile isn't animated")
                    elif len(source) != len(images):
                        problems.append(f"{tid}: faces.{face} needs one file per side view ({len(images)})")
                    refs.extend((f"faces.{face}[{i}]", value) for i, value in enumerate(source))
                else:
                    refs.append((f"faces.{face}", source))
            for face in require_faces:
                if face not in faces:
                    problems.append(f"{tid}: missing required face '{face}'")
            for where, file_name in refs:
                why = reference_problem(file_name)
                if why:
                    problems.append(f"{tid}: {where} {why}: {file_name!r}")
                    continue
                paths = by_name.get(posixpath.basename(file_name.replace("\\", "/")), [])
                if not paths:
                    problems.append(f"{tid}: {where} {file_name} is not in the bundle")
                    continue
                if len(paths) > 1:
                    continue  # already reported as ambiguous
                data = zf.read(paths[0])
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
        notes["tiles"] = sorted(seen_ids)
        notes["version"] = version
        if reference_path:
            with open(reference_path, encoding="utf-8") as f:
                reference = json.load(f)
            by_id = {t.get("id"): t for t in tiles if isinstance(t, dict)}
            for ref in reference.get("tiles", []):
                got = by_id.get(ref.get("id"))
                if got is None:
                    problems.append(f"{ref.get('id')}: in the reference but not in the bundle")
                    continue
                for field in SAME_FIELDS:
                    if ref.get(field) != got.get(field):
                        problems.append(f"{ref.get('id')}: {field} differs from the reference")
                ref_props, got_props = ref.get("properties") or {}, got.get("properties")
                if not isinstance(got_props, dict) and ref_props:
                    problems.append(f"{ref.get('id')}: properties differs from the reference")
                elif isinstance(got_props, dict):
                    for key, value in ref_props.items():
                        if got_props.get(key, object()) != value:
                            problems.append(f"{ref.get('id')}: properties.{key} differs from the reference")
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
