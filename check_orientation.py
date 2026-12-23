"""Checks the rendered orientation fixture (#158): each face's markers on the expected edges.

  python check_orientation.py RENDER_DIR [NAME]   # NAME defaults to orientation_fixture

Reads NAME__top.png, NAME__bottom.png and NAME__front.png from RENDER_DIR and classifies the colour near
each edge (lit, so by hue, not exact values). Exit code 0 when every expectation holds.
"""
import colorsys
import json
import os
import sys

from png_lite import read_rgba

# name -> reference hue (0..1); grey is told apart by low saturation.
HUES = {"red": 0.0, "orange": 0.08, "yellow": 0.15, "blue": 0.63, "magenta": 0.83}


def classify(rgba):
    r, g, b, a = rgba
    if a < 128:
        return "transparent"
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if s < 0.25:
        return "grey"
    return min(HUES, key=lambda name: min(abs(h - HUES[name]), 1 - abs(h - HUES[name])))


# Where to sample, as fractions of the image (x right, y down from the top): one voxel is 1/10.
SAMPLES = {
    "top centre": (0.5, 0.05),
    "right centre": (0.95, 0.5),
    "top-right": (0.95, 0.05),
    "bottom-left": (0.05, 0.95),
    "left centre": (0.05, 0.5),
}
EXPECTED = {
    # Top view: image up = back (blue edge), right = +X (red edge), back-right corner magenta.
    "top": {"top centre": "blue", "right centre": "red", "top-right": "magenta", "bottom-left": "grey", "left centre": "grey"},
    # Bottom view: image up = front (yellow edge), right = +X (red edge), front-right corner orange.
    "bottom": {"top centre": "yellow", "right centre": "red", "top-right": "orange", "bottom-left": "grey", "left centre": "grey"},
    # Front view (unchanged camera): bottom row is the bottom layer's yellow front edge; top-right is red.
    "front": {"bottom-left": "yellow", "top-right": "red", "left centre": "grey"},
}


def main(render_dir, name):
    report, ok = {}, True
    for face, expected in EXPECTED.items():
        path = os.path.join(render_dir, f"{name}__{face}.png")
        width, height, rows = read_rgba(open(path, "rb").read())
        found = {}
        for label, want in expected.items():
            fx, fy = SAMPLES[label]
            got = classify(rows[min(height - 1, int(fy * height))][min(width - 1, int(fx * width))])
            found[label] = {"expected": want, "found": got, "ok": got == want}
            ok = ok and got == want
        report[face] = found
    print(json.dumps({"ok": ok, "faces": report}, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "orientation_fixture"))
