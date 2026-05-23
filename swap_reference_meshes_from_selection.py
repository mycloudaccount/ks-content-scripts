import bpy


# Usage in Blender:
# 1. Open the reference .blend file.
# 2. Select the target reference objects to replace.
# 3. Shift-select the weapon mesh last so it becomes the active object.
# 4. Run this script from the Scripting workspace.
#
# The active mesh object is treated as the weapon source.
# Every other selected mesh object keeps its transform/parenting and receives
# a copied mesh from the source object.


COPY_MATERIALS = True
HIDE_SOURCE_AFTER_SWAP = False


def ensure_object_mode():
    active_object = bpy.context.view_layer.objects.active
    if active_object is not None and active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


def copy_source_mesh_to_target(source_object, target_object):
    old_mesh = target_object.data
    replacement_mesh = source_object.data.copy()
    target_object.data = replacement_mesh

    if COPY_MATERIALS:
        target_object.data.materials.clear()
        for material in source_object.data.materials:
            target_object.data.materials.append(material)

    if old_mesh is not None and old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)


def main():
    ensure_object_mode()

    source_object = bpy.context.view_layer.objects.active
    selected_objects = list(bpy.context.selected_objects)

    if source_object is None or source_object.type != "MESH":
        raise RuntimeError("The active object must be the weapon mesh source.")

    target_objects = [
        obj for obj in selected_objects if obj != source_object and obj.type == "MESH"
    ]
    if not target_objects:
        raise RuntimeError("Select at least one target reference mesh plus the source mesh.")

    for target_object in target_objects:
        copy_source_mesh_to_target(source_object, target_object)
        print(f"Replaced mesh on {target_object.name} using {source_object.name}")

    if HIDE_SOURCE_AFTER_SWAP:
        source_object.hide_set(True)
        source_object.hide_render = True

    bpy.context.view_layer.update()
    print(f"Finished replacing {len(target_objects)} reference mesh object(s).")


main()
