"""Unit tests for validate_tile_bundle.py (#158). Standard library only:  python -m unittest test_validate_tile_bundle"""
import io
import json
import os
import tempfile
import unittest
import zipfile

import png_lite
from validate_tile_bundle import check

SIDES = ["right", "back", "left", "front"]


def png_bytes(size=8):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "x.png")
        png_lite.write_rgba(path, size, size, [(10, 20, 30, 255)] * (size * size))
        with open(path, "rb") as f:
            return f.read()


PNG = png_bytes()


def tile(tid, faces=None, **extra):
    entry = {"id": tid, "kind": "tile", "images": {v: f"{tid}__{v}.png" for v in SIDES}, "variants": list(SIDES)}
    if faces is not None:
        entry["faces"] = faces
    entry.update(extra)
    return entry


def bundle(tiles, version=1, extra_files=(), skip=(), manifest=None):
    """A zip holding tiles.json and a PNG for every referenced file (except `skip`), plus `extra_files`."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("tiles.json", manifest if manifest is not None else json.dumps({"version": version, "tiles": tiles}))
        names = set()
        for t in tiles:
            if not isinstance(t, dict):
                continue
            for v in (t.get("images") or {}).values():
                names.add(v)
            for v in (t.get("faces") or {}).values():
                names.update(v if isinstance(v, list) else [v])
        for name in sorted(n for n in names if isinstance(n, str) and n and n not in skip and ".." not in n and not n.startswith("/")):
            zf.writestr(name, PNG)
        for name, data in extra_files:
            zf.writestr(name, data)
    path = os.path.join(tempfile.mkdtemp(), "tiles_bundle.zip")
    with open(path, "wb") as f:
        f.write(buf.getvalue())
    return path


def problems(path, **kw):
    return check(path, size=8, **kw)[0]


class ValidateTileBundle(unittest.TestCase):
    def test_valid_v1_and_v2(self):
        self.assertEqual(problems(bundle([tile("a"), tile("b")])), [])
        faces = {"top": "a__top.png", "bottom": "a__bottom.png"}
        self.assertEqual(problems(bundle([tile("a", faces), tile("b")], version=2)), [])

    def test_duplicate_tile_ids(self):
        self.assertIn("a: duplicate tile id", problems(bundle([tile("a"), tile("a")])))

    def test_ambiguous_file_names(self):
        path = bundle([tile("a")], extra_files=[("sub/a__front.png", PNG)])
        self.assertTrue(any(p.startswith("ambiguous file name a__front.png") for p in problems(path)))
        path = bundle([tile("a")], extra_files=[("old/tiles.json", b"{}")])
        self.assertTrue(any(p.startswith("ambiguous file name tiles.json") for p in problems(path)))

    def test_version(self):
        for bad in (True, 3, "2", None, 2.0):
            with self.subTest(version=bad):
                self.assertTrue(any("is not 1 or 2" in p for p in problems(bundle([tile("a")], version=bad))))
        self.assertIn("version 2 but faces absent", problems(bundle([tile("a")], version=2)))
        self.assertIn("version 1 but faces present", problems(bundle([tile("a", {"top": "a__top.png"})], version=1)))

    def test_malformed_references(self):
        bad = tile("a")
        bad["images"]["front"] = ""
        bad["images"]["left"] = 7
        bad["images"]["back"] = "../secret.png"
        bad["images"]["right"] = "/abs.png"
        found = problems(bundle([bad]))
        self.assertTrue(any("images.front is not a file name" in p for p in found))
        self.assertTrue(any("images.left is not a file name" in p for p in found))
        self.assertTrue(any("images.back goes outside the bundle" in p for p in found))
        self.assertTrue(any("images.right is an absolute path" in p for p in found))

    def test_missing_file_and_bad_tiles(self):
        self.assertIn("a: images.front a__front.png is not in the bundle", problems(bundle([tile("a")], skip={"a__front.png"})))
        self.assertIn("tile #0 is not an object", problems(bundle(["x"])))
        self.assertIn("tile #0 has no id", problems(bundle([{"id": " ", "images": {}}])))
        self.assertTrue(any("does not parse" in p for p in problems(bundle([], manifest="{nope"))))

    def test_faces_rules(self):
        self.assertIn("a: images holds 'top' (a face, not a side view)", problems(bundle([tile("a", images={**tile("a")["images"], "top": "a__top.png"}, variants=SIDES + ["top"])])))
        self.assertIn("a: unknown face 'side'", problems(bundle([tile("a", {"side": "a__side.png"})], version=2)))
        frames = [f"a__top_{i}.png" for i in range(4)]
        self.assertIn("a: faces.top is a frame list but the tile isn't animated", problems(bundle([tile("a", {"top": frames})], version=2)))
        animated = {"properties": {"editorAnimated": True}}
        self.assertEqual(problems(bundle([tile("a", {"top": frames}, **animated)], version=2)), [])
        self.assertIn("a: faces.top needs one file per side view (4)", problems(bundle([tile("a", {"top": frames[:3]}, **animated)], version=2)))

    def test_reference_compatibility(self):
        ref = os.path.join(tempfile.mkdtemp(), "ref.json")
        with open(ref, "w") as f:
            json.dump({"version": 1, "tiles": [tile("a"), tile("b")]}, f)
        faces = {"top": "a__top.png", "bottom": "a__bottom.png"}
        self.assertEqual(problems(bundle([tile("a", faces), tile("b")], version=2), reference_path=ref), [])
        changed = tile("b", uiColor="bg-red-500")
        self.assertIn("b: uiColor differs from the reference", problems(bundle([tile("a"), changed]), reference_path=ref))
        self.assertIn("b: in the reference but not in the bundle", problems(bundle([tile("a")]), reference_path=ref))

    def test_reference_properties_are_additive(self):
        ref = os.path.join(tempfile.mkdtemp(), "ref.json")
        base = {"biome": "grassland", "type": "dirt_grass"}
        with open(ref, "w") as f:
            json.dump({"version": 1, "tiles": [tile("a", properties=dict(base))]}, f)
        added = tile("a", properties={**base, "family": "grass_dirt", "familyVariant": "plain"})
        self.assertEqual(problems(bundle([added]), reference_path=ref), [])
        changed = tile("a", properties={**base, "type": "grass"})
        self.assertIn("a: properties.type differs from the reference", problems(bundle([changed]), reference_path=ref))
        removed = tile("a", properties={"biome": "grassland"})
        self.assertIn("a: properties.type differs from the reference", problems(bundle([removed]), reference_path=ref))


if __name__ == "__main__":
    unittest.main()
