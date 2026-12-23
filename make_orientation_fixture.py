"""Writes the #158 orientation fixture: a 10x10x10 grey block with coloured edges, as a .vox.

Its markers make every face's orientation checkable (check_orientation.py):
  top layer (z = 9):    back edge (y = 9) blue, right edge (x = 9) red, back-right corner magenta
  bottom layer (z = 0): front edge (y = 0) yellow, right edge (x = 9) red, front-right corner orange
Expected renders (tile_render.py conventions): top image up = back, bottom image up = front, both with
image right = +X. A mirrored or rotated face puts a marker on the wrong edge.

  python make_orientation_fixture.py OUT.vox
"""
import struct
import sys

GREY, RED, BLUE, MAGENTA, YELLOW, ORANGE = 10, 20, 30, 40, 50, 60
COLOURS = {
    GREY: (128, 128, 128, 255),
    RED: (220, 40, 40, 255),
    BLUE: (40, 70, 220, 255),
    MAGENTA: (220, 40, 220, 255),
    YELLOW: (230, 210, 40, 255),
    ORANGE: (240, 140, 30, 255),
}


def colour_at(x, y, z):
    if z == 9:
        if x == 9 and y == 9:
            return MAGENTA
        if y == 9:
            return BLUE
        if x == 9:
            return RED
    if z == 0:
        if x == 9 and y == 0:
            return ORANGE
        if y == 0:
            return YELLOW
        if x == 9:
            return RED
    return GREY


def chunk(kind, content, children=b""):
    return kind + struct.pack("<ii", len(content), len(children)) + content + children


def main(path):
    voxels = [(x, y, z, colour_at(x, y, z)) for x in range(10) for y in range(10) for z in range(10)]
    size = chunk(b"SIZE", struct.pack("<iii", 10, 10, 10))
    xyzi = chunk(b"XYZI", struct.pack("<i", len(voxels)) + b"".join(bytes(v) for v in voxels))
    palette = bytearray()
    for index in range(1, 257):
        palette.extend(COLOURS.get(index, (0, 0, 0, 255)))
    rgba = chunk(b"RGBA", bytes(palette))
    data = b"VOX " + struct.pack("<i", 150) + chunk(b"MAIN", b"", size + xyzi + rgba)
    with open(path, "wb") as f:
        f.write(data)
    print(f"wrote {path}: {len(voxels)} voxels")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
