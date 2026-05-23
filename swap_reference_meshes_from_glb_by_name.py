import bpy
import os
import sys


# Usage in Blender:
# 1. Open the destination .blend file that contains the reference objects.
# 2. Run this script from the Scripting workspace.
# 3. Optionally edit TARGET_NAME_PATTERNS below.
#
# Optional CLI usage:
# blender "file.blend" --python swap_reference_meshes_from_glb_by_name.py -- "C:\path\to\file.glb"


DEFAULT_GLB_PATH = r"C:\myapps\temp\meshtint-characters\catalog-work\runtime\bodies\character-01.glb"
TARGET_NAME_PATTERNS = [
    "Shield 01",
    "Shield",
]
COPY_MATERIALS = True
DELETE_IMPORTED_SOURCE_OBJECTS = True


def resolve_glb_path():
    if "--" in sys.argv:
        extra_args = sys.argv[sys.argv.index("--") + 1:]
        if extra_args:
            return extra_args[0]
    return DEFAULT_GLB_PATH


def ensure_object_mode():
    active_object = bpy.context.view_layer.objects.active
    if active_object is not None and active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


def normalize_name(value):
    return "".join(ch.lower() for ch in value if not ch.isspace() and ch not in "_-.")


def find_target_objects():
    normalized_patterns = [normalize_name(pattern) for pattern in TARGET_NAME_PATTERNS]
    targets = []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        normalized_object_name = normalize_name(obj.name)
        if any(pattern in normalized_object_name for pattern in normalized_patterns):
            targets.append(obj)
    return targets


def import_glb_objects(glb_path):
    existing_names = {obj.name for obj in bpy.context.scene.objects}
    bpy.ops.import_scene.gltf(filepath=glb_path)
    return [obj for obj in bpy.context.scene.objects if obj.name not in existing_names]


def pick_source_mesh(imported_objects, glb_path):
    mesh_objects = [
        obj
        for obj in imported_objects
        if obj.type == "MESH" and getattr(obj, "data", None) is not None
    ]
    if not mesh_objects:
        raise RuntimeError(f"No mesh objects were imported from {glb_path}.")
    return mesh_objects[0]


def replace_target_mesh(source_object, target_object):
    old_mesh = target_object.data
    replacement_mesh = source_object.data.copy()
    target_object.data = replacement_mesh

    if COPY_MATERIALS:
        target_object.data.materials.clear()
        for material in source_object.data.materials:
            target_object.data.materials.append(material)

    if old_mesh is not None and old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)


def delete_objects(objects):
    removable_meshes = []
    for obj in objects:
        if obj.type == "MESH" and getattr(obj, "data", None) is not None:
            removable_meshes.append(obj.data)

    for obj in objects:
        if obj.name in bpy.data.objects:
            bpy.data.objects.remove(obj)

    for mesh in removable_meshes:
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def main():
    ensure_object_mode()

    glb_path = resolve_glb_path()
    if not os.path.isfile(glb_path):
        raise RuntimeError(f"GLB file was not found: {glb_path}")

    target_objects = find_target_objects()
    if not target_objects:
        raise RuntimeError(
            "No target reference mesh objects matched: "
            + ", ".join(TARGET_NAME_PATTERNS)
        )

    imported_objects = import_glb_objects(glb_path)
    source_object = pick_source_mesh(imported_objects, glb_path)

    for target_object in target_objects:
        replace_target_mesh(source_object, target_object)
        print(f"Replaced mesh on {target_object.name} using {source_object.name}")

    if DELETE_IMPORTED_SOURCE_OBJECTS:
        delete_objects(imported_objects)

    bpy.context.view_layer.update()
    print(
        f"Finished replacing {len(target_objects)} target mesh object(s) "
        f"from {glb_path} using patterns: {', '.join(TARGET_NAME_PATTERNS)}"
    )


main()
