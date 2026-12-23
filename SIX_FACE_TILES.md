# Six-face tiles (#158)

Tiles get authored **top** and **bottom** pictures, rendered from the same model as the four side views.
They're stored in the manifest's optional `faces` map (manifest version 2), never in `images` or `variants`,
so clients that don't know about faces behave exactly as before. Design and review:
[ks-game-editor#158](https://github.com/mycloudaccount/ks-game-editor/issues/158).

## Manifest v2 (additive)
```json
{ "version": 2, "tiles": [{
  "id": "minecraft_dirt_grass",
  "images":   { "right": "…__right.png", "back": "…__back.png", "left": "…__left.png", "front": "…__front.png" },
  "variants": ["right", "back", "left", "front"],
  "faces":    { "top": "…__top.png", "bottom": "…__bottom.png" }
}]}
```
- `images` and `variants` are the side views, and an animated tile's frames, exactly as in v1.
- `faces.top` / `faces.bottom` are optional file names. A list (one file per side view, in `variants`
  order) is reserved for animated faces in #157 and only valid on tiles with `properties.editorAnimated`.
- `version` is 2 exactly when some tile has `faces`. Without faces the output is v1, unchanged.

## Orientation conventions
Every face is 256 × 256 RGBA, orthographic, rendered from the same model with the same fit and lighting as the
sides. The side cameras are unchanged.
- **top:** looking straight down. Image up = **back** (+Y), image right = +X, the same right as the front view.
- **bottom:** looking straight up. Image up = **front** (−Y), image right = +X. No mirroring.

The orientation fixture (`make_orientation_fixture.py`, checked by `check_orientation.py`) puts coloured
markers on the back, front and +X edges, so a rotated or mirrored face fails the check.

## Tools
| File | What it does |
|---|---|
| `tile_render.py` | Renders a folder of OBJ models. New config, both off by default: `face_views` (e.g. `["top", "bottom"]`) and `write_local_bundle_zip` (write `tiles_bundle.zip` locally when not uploading). |
| `tile_render_config.six_face.local.json` | A local, offline six-face config: faces on, upload off, local zip on. Set `input_dir` and `output_dir`. The shipped `tile_render_config.json` is unchanged. |
| `vox_to_obj.py` | Scripted VOX→OBJ in MagicaVoxel's export convention, plus the palette `.mtl`/`.png` an OBJ needs (`--palette-only` for an existing export). Never modifies the `.vox`. |
| `make_orientation_fixture.py`, `check_orientation.py` | The orientation fixture and its check. |
| `validate_tile_bundle.py` | Validates a bundle: manifest v1/v2, references, 256 × 256 8-bit RGBA images, no face in `images`, and with `--reference` that a v2 bundle leaves every v1 field unchanged. |
| `png_lite.py` | Standard-library PNG read/write shared by the tools (no extra packages, so it also runs in Blender's Python). |

## Offline run (no upload)
```powershell
# 1. Models: MagicaVoxel OBJ exports (or vox_to_obj.py output) with their .mtl/.png, in input_dir.
python vox_to_obj.py path\to\model.vox input_dir --palette-only   # palette + material for an existing export
# 2. Render with faces into a local bundle (set input_dir/output_dir in the config first).
& "C:\Program Files\Blender Foundation\Blender 5.0\blender.exe" -b --factory-startup --python tile_render.py -- --config tile_render_config.six_face.local.json
# 3. Validate against the current v1 manifest.
python validate_tile_bundle.py output_dir\tiles_bundle.zip --reference current_v1_tiles.json --require-faces top,bottom
```
Shipping a v2 bundle changes how tops and bottoms look in existing worlds. It needs its own approval, and no
upload happens in an offline run.
