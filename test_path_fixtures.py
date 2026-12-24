"""Regression tests for the #164 path tools, self-contained (synthetic voxels and PNGs; no Blender, no ks-content).

  python -m unittest test_path_fixtures
"""
import io
import json
import os
import struct
import tempfile
import unittest
import zipfile

from PIL import Image

import build_path_bundle
import check_path_fixtures
import make_path_fixtures as mpf

SIZE = 10
GREEN = [(0x00, 0xDD, 0x00), (0x00, 0xBB, 0x00)]
SOIL = [(0x88, 0, 0), (0x77, 0, 0), (0x55, 0, 0)]
STONE = [(0x77, 0x77, 0x77), (0x55, 0x55, 0x55), (0x44, 0x44, 0x44)]


def solid(colour_at):
    return {(x, y, z): colour_at(x, y, z) for x in range(SIZE) for y in range(SIZE) for z in range(SIZE)}


def synthetic_sources(directory):
    """A grass tile with a two-voxel cap, plus dirt and stone, written with make_path_fixtures' own writer."""
    grass = solid(lambda x, y, z: GREEN[(x + y + z) % 2] if z >= SIZE - 2 else SOIL[(x * 3 + y + z) % 3])
    dirt = solid(lambda x, y, z: SOIL[(x + 2 * y + z) % 3])
    stone = solid(lambda x, y, z: STONE[(2 * x + y + z) % 3])
    for name, model in (("minecraft_dirt_grass", grass), ("minecraft_dirt", dirt), ("minecraft_stone", stone)):
        mpf.write_vox(os.path.join(directory, name + ".vox"), model)


def png(colour):
    buffer = io.BytesIO()
    Image.new("RGBA", (16, 16), colour).save(buffer, "PNG")
    return buffer.getvalue()


class PathFixtures(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        synthetic_sources(self.dir)

    def test_generator_invariants(self):
        plains, out, masks, cap = mpf.build(self.dir)
        self.assertEqual(mpf.check(plains, out, masks, cap), [])
        self.assertEqual(sorted(out), sorted(build_path_bundle.NEW_TILES))
        grass = plains["minecraft_dirt_grass"]
        for name, model in out.items():
            plain = plains["minecraft_mossy_stone" if "mossy" in name else "minecraft_dirt_grass"]
            # Front and back slices identical to the plain tile, voxel for voxel.
            for y in (0, SIZE - 1):
                self.assertTrue(all(model[(x, y, z)] == plain[(x, y, z)] for x in range(SIZE) for z in range(SIZE)), name)
        # Mossy stone: stone under the cap mask's approved colours, nothing else changed.
        mossy = out["minecraft_mossy_stone"]
        for p, c in mossy.items():
            self.assertEqual(c, mpf.GREENS[grass[p]] if p in cap else STONE[(2 * p[0] + p[1] + p[2]) % 3])
        # Joins: the x = 0 / x = 9 columns are exactly the six path rows wherever a path reaches them.
        self.assertEqual({y for (x, y) in masks["straight"] if x == 0}, set(range(2, 8)))
        self.assertEqual({y for (x, y) in masks["start"] if x == 9}, set(range(2, 8)))
        self.assertEqual({y for (x, y) in masks["end"] if x == 9}, set())

    def test_generator_is_deterministic(self):
        a, b = mpf.build(self.dir)[1], mpf.build(self.dir)[1]
        self.assertEqual(a, b)

    def test_bundle_aliases_exactly_the_unchanged_faces(self):
        fixtures = os.path.join(self.dir, "fixtures")
        os.makedirs(fixtures)
        _, out, _, _ = mpf.build(self.dir)
        for name, model in out.items():
            mpf.write_vox(os.path.join(fixtures, name + ".vox"), model)
        render = os.path.join(self.dir, "render")
        os.makedirs(render)
        tiles = []
        for i, name in enumerate(build_path_bundle.NEW_TILES):
            faces = {f: f"{name}__{f}.png" for f in ("top", "bottom")}
            images = {v: f"{name}__{v}.png" for v in ("right", "back", "left", "front")}
            for file in [*faces.values(), *images.values()]:
                open(os.path.join(render, file), "wb").write(png((i, 0, 0, 255)))
            open(os.path.join(render, name + ".obj"), "w").write("# obj\n")
            tiles.append({"id": name, "images": images, "faces": faces, "metadata": {"sourceModel": name + ".obj"}, "properties": {}})
        json.dump({"version": 2, "tiles": tiles}, open(os.path.join(render, "tiles.json"), "w"))
        base = os.path.join(self.dir, "base.zip")
        plain = {"id": "minecraft_dirt_grass", "images": {v: f"minecraft_dirt_grass__{v}.png" for v in ("right", "back", "left", "front")},
                 "faces": {f: f"minecraft_dirt_grass__{f}.png" for f in ("top", "bottom")}, "properties": {"type": "dirt_grass"}}
        with zipfile.ZipFile(base, "w") as z:
            z.writestr("tiles.json", json.dumps({"version": 2, "tiles": [plain]}))
            for file in [*plain["images"].values(), *plain["faces"].values()]:
                z.writestr(file, png((200, 0, 0, 255)))
        out_zip = os.path.join(self.dir, "out.zip")
        build_path_bundle.main(base, render, fixtures, self.dir, out_zip)
        with zipfile.ZipFile(out_zip) as z:
            manifest = json.loads(z.read("tiles.json"))
            names = set(z.namelist())
        by_id = {t["id"]: t for t in manifest["tiles"]}
        self.assertEqual(by_id["minecraft_dirt_grass"]["properties"]["family"], "grass_dirt")
        expected_alias = {"start": {"front", "back", "bottom", "left"}, "straight": {"front", "back", "bottom"}, "end": {"front", "back", "bottom", "right"}}
        for family, plain_id in (("dirt_grass", "minecraft_dirt_grass"), ("mossy_stone", "minecraft_mossy_stone")):
            for variant, aliased in expected_alias.items():
                tile = by_id[f"minecraft_{family}_path_{variant}"]
                pictures = {**tile["images"], **tile["faces"]}
                plain_pictures = {**by_id[plain_id]["images"], **by_id[plain_id]["faces"]}
                for face, name in pictures.items():
                    self.assertIn(name, names)
                    if face in aliased:
                        self.assertEqual(name, plain_pictures[face], f"{tile['id']}.{face} should be the plain tile's")
                    else:
                        self.assertNotEqual(name, plain_pictures[face], f"{tile['id']}.{face} should be its own")

    def _inputs(self, with_stone=True):
        """Fixtures, a fake render of the seven new tiles, and a base bundle with plain grass (and stone)."""
        fixtures = os.path.join(self.dir, "fixtures")
        os.makedirs(fixtures, exist_ok=True)
        _, out, _, _ = mpf.build(self.dir)
        for name, model in out.items():
            mpf.write_vox(os.path.join(fixtures, name + ".vox"), model)
        render = os.path.join(self.dir, "render")
        os.makedirs(render, exist_ok=True)
        tiles = []
        for i, name in enumerate(build_path_bundle.NEW_TILES):
            faces = {f: f"{name}__{f}.png" for f in ("top", "bottom")}
            images = {v: f"{name}__{v}.png" for v in ("right", "back", "left", "front")}
            for file in [*faces.values(), *images.values()]:
                open(os.path.join(render, file), "wb").write(png((i, 0, 0, 255)))
            open(os.path.join(render, name + ".obj"), "w").write("# obj\n")
            variant = "plain" if name == "minecraft_mossy_stone" else "path_" + name.rsplit("_", 1)[1]
            props = {"family": "mossy_stone" if "mossy" in name else "grass_dirt", "familyVariant": variant}
            tiles.append({"id": name, "images": images, "faces": faces, "metadata": {"sourceModel": name + ".obj"}, "properties": props})
        json.dump({"version": 2, "tiles": tiles}, open(os.path.join(render, "tiles.json"), "w"))
        base = os.path.join(self.dir, "base.zip")
        plains = ["minecraft_dirt_grass"] + (["minecraft_stone"] if with_stone else [])
        manifest = []
        with zipfile.ZipFile(base, "w") as z:
            for pid in plains:
                t = {"id": pid, "images": {v: f"{pid}__{v}.png" for v in ("right", "back", "left", "front")},
                     "faces": {f: f"{pid}__{f}.png" for f in ("top", "bottom")}, "metadata": {"sourceModel": pid + ".obj"},
                     "properties": {"type": pid}}
                manifest.append(t)
                for file in [*t["images"].values(), *t["faces"].values()]:
                    z.writestr(file, png((200, 0, 0, 255)))
                z.writestr(pid + ".obj", "# plain obj\n")
            z.writestr("tiles.json", json.dumps({"version": 2, "tiles": manifest}))
        return base, render, fixtures

    def test_fallback_keeps_ids_and_shows_plain_art(self):
        base, render, fixtures = self._inputs()
        out_zip = os.path.join(self.dir, "fallback.zip")
        build_path_bundle.main(base, render, fixtures, self.dir, out_zip, fallback=True)
        with zipfile.ZipFile(out_zip) as z:
            manifest = json.loads(z.read("tiles.json"))
            names = set(z.namelist())
        by_id = {t["id"]: t for t in manifest["tiles"]}
        self.assertEqual(sorted(by_id), sorted(["minecraft_dirt_grass", "minecraft_stone", *build_path_bundle.NEW_TILES]))
        for tile_id in build_path_bundle.NEW_TILES:
            tile, source = by_id[tile_id], by_id[build_path_bundle.fallback_of(tile_id)]
            self.assertEqual({**tile["images"], **tile["faces"]}, {**source["images"], **source["faces"]}, tile_id)
            self.assertEqual(tile["metadata"]["sourceModel"], source["metadata"]["sourceModel"])
            self.assertIn("family", tile["properties"])  # family metadata kept
        # Nothing new is shipped: no file of a new tile is in the bundle.
        self.assertFalse(any(n.startswith(tuple(build_path_bundle.NEW_TILES)) for n in names), sorted(names))

    def test_builds_are_byte_identical(self):
        base, render, fixtures = self._inputs()
        for fallback in (False, True):
            a, b = os.path.join(self.dir, "a.zip"), os.path.join(self.dir, "b.zip")
            build_path_bundle.main(base, render, fixtures, self.dir, a, fallback=fallback)
            build_path_bundle.main(base, render, fixtures, self.dir, b, fallback=fallback)
            self.assertEqual(open(a, "rb").read(), open(b, "rb").read(), f"fallback={fallback}")

    def test_checker_compares_exact_rgba(self):
        a = Image.new("RGBA", (8, 8), (10, 20, 30, 255))
        b = a.copy()
        self.assertEqual(check_path_fixtures.differing(a, b), 0)
        b.putpixel((3, 3), (10, 20, 31, 255))  # one channel, by one
        self.assertEqual(check_path_fixtures.differing(a, b), 1)
        c = a.copy()
        c.putpixel((0, 0), (10, 20, 30, 254))  # alpha only
        self.assertEqual(check_path_fixtures.differing(a, c), 1)


if __name__ == "__main__":
    unittest.main()
