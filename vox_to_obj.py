"""Scripted VOX -> OBJ for the tile pipeline (#158), in MagicaVoxel's own OBJ export convention.

The tile renders (tile_render.py) are made from MagicaVoxel's OBJ export. This writes the same convention
from a .vox file, so a model can be exported reproducibly offline:
  - one model per file (a 10x10x10 tile); every exposed voxel side becomes a quad;
  - OBJ x = voxel x (centred), OBJ y = voxel z (up, from 0), OBJ z = -voxel y (centred), 0.1 per voxel
    (MagicaVoxel's scale for these models), so after Blender's OBJ import "front" is the y = 0 side;
  - one material "palette" whose texture is the model's 256 x 1 palette; colour index i is at
    u = (i - 0.5) / 256, v = 0.5.
It also writes the palette texture and .mtl, which tile_render.py needs for any MagicaVoxel OBJ (the tile
bundle ships the .obj without them). It never modifies the .vox.

  python vox_to_obj.py MODEL.vox OUT_DIR             # MODEL.obj, MODEL.mtl, MODEL.png in OUT_DIR
  python vox_to_obj.py MODEL.vox OUT_DIR --palette-only  # only MODEL.mtl and MODEL.png (for an existing OBJ)
"""
import os
import struct
import sys

from png_lite import write_rgba

VOXEL_SIZE = 0.1


def read_vox(path):
    data = open(path, "rb").read()
    if data[:4] != b"VOX ":
        raise ValueError(f"{path}: not a MagicaVoxel file")
    sizes, models, palette = [], [], None

    def walk(offset, end):
        nonlocal palette
        while offset < end:
            kind = data[offset:offset + 4]
            content, children = struct.unpack_from("<ii", data, offset + 4)
            body = offset + 12
            if kind == b"SIZE":
                sizes.append(struct.unpack_from("<iii", data, body))
            elif kind == b"XYZI":
                count = struct.unpack_from("<i", data, body)[0]
                models.append([tuple(data[body + 4 + i * 4: body + 8 + i * 4]) for i in range(count)])
            elif kind == b"RGBA":
                palette = [tuple(data[body + i * 4: body + i * 4 + 4]) for i in range(256)]
            elif kind == b"MAIN":
                walk(body + content, body + content + children)
            offset = body + content + children

    walk(8, len(data))
    if len(models) != 1:
        raise ValueError(f"{path}: expected one model, found {len(models)}")
    if palette is None:
        raise ValueError(f"{path}: no RGBA palette chunk")
    return sizes[0], models[0], palette


# Outward faces in OBJ space: (normal, neighbour offset in voxel space, corners as (x, y, z) in 0/1 of the
# voxel's OBJ box), corners counter-clockwise seen from outside.
FACES = [
    ((-1, 0, 0), (-1, 0, 0), [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)]),
    ((1, 0, 0), (1, 0, 0), [(1, 0, 1), (1, 0, 0), (1, 1, 0), (1, 1, 1)]),
    ((0, 0, 1), (0, -1, 0), [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]),
    ((0, 0, -1), (0, 1, 0), [(1, 0, 0), (0, 0, 0), (0, 1, 0), (1, 1, 0)]),
    ((0, -1, 0), (0, 0, -1), [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)]),
    ((0, 1, 0), (0, 0, 1), [(0, 1, 1), (1, 1, 1), (1, 1, 0), (0, 1, 0)]),
]


def obj_box_origin(vx, vy, vz, size):
    sx, sy, _sz = size
    return ((vx - sx / 2) * VOXEL_SIZE, vz * VOXEL_SIZE, (sy / 2 - vy - 1) * VOXEL_SIZE)


def write_palette(out_dir, name, palette):
    write_rgba(os.path.join(out_dir, f"{name}.png"), 256, 1, palette)
    with open(os.path.join(out_dir, f"{name}.mtl"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# MagicaVoxel-style material (#158 vox_to_obj.py)\n")
        f.write("newmtl palette\nillum 1\nKa 0.000 0.000 0.000\nKd 1.000 1.000 1.000\nKs 0.000 0.000 0.000\n")
        f.write(f"map_Kd {name}.png\n")


def write_obj(out_dir, name, size, voxels):
    occupied = {(x, y, z): c for x, y, z, c in voxels}
    used = sorted({c for *_xyz, c in voxels})
    uv_index = {c: i + 1 for i, c in enumerate(used)}
    vertex_index, vertices, faces = {}, [], []
    for (vx, vy, vz), colour in sorted(occupied.items()):
        ox, oy, oz = obj_box_origin(vx, vy, vz, size)
        for n, (normal, (dx, dy, dz), corners) in enumerate(FACES):
            if (vx + dx, vy + dy, vz + dz) in occupied:
                continue
            ids = []
            for cx, cy, cz in corners:
                key = (round(ox + cx * VOXEL_SIZE, 6), round(oy + cy * VOXEL_SIZE, 6), round(oz + cz * VOXEL_SIZE, 6))
                if key not in vertex_index:
                    vertices.append(key)
                    vertex_index[key] = len(vertices)
                ids.append(vertex_index[key])
            faces.append((ids, uv_index[colour], n + 1))
    with open(os.path.join(out_dir, f"{name}.obj"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# vox_to_obj.py (#158), MagicaVoxel OBJ convention\n")
        f.write(f"mtllib {name}.mtl\nusemtl palette\n")
        for normal, _offset, _corners in FACES:
            f.write("vn %d %d %d\n" % normal)
        for c in used:
            f.write("vt %.6f 0.5\n" % ((c - 0.5) / 256))
        for x, y, z in vertices:
            f.write("v %g %g %g\n" % (x, y, z))
        for ids, t, n in faces:
            f.write("f " + " ".join(f"{v}/{t}/{n}" for v in ids) + "\n")
    return len(vertices), len(faces)


def main(argv):
    if len(argv) < 3:
        raise SystemExit(__doc__)
    vox_path, out_dir = argv[1], argv[2]
    palette_only = "--palette-only" in argv[3:]
    name = os.path.splitext(os.path.basename(vox_path))[0]
    os.makedirs(out_dir, exist_ok=True)
    size, voxels, palette = read_vox(vox_path)
    write_palette(out_dir, name, palette)
    if palette_only:
        print(f"{name}: palette and material written")
        return
    nv, nf = write_obj(out_dir, name, size, voxels)
    print(f"{name}: {len(voxels)} voxels -> {nv} vertices, {nf} faces")


if __name__ == "__main__":
    main(sys.argv)
