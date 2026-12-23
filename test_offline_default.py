"""Offline-default regression for tile_render.py (#158): no cloud SDK, client or network use by default.

Runs tile_render.run() inside Blender with a guard that refuses any `azure` import, any socket connection
and any DNS lookup, and records any call to the blob helpers. Two runs:
  1. the shipped tile_render_config.json, unmodified (only the input/output folders are given on the
     command line): it must finish, write the local tiles_bundle.zip, and make no cloud call;
  2. no config at all (the script's own defaults): it must make no cloud call before or during the run.
     The defaults carry no tile metadata, so the run stops at the manifest's required biome/type check,
     which is expected and reported.

  blender -b --factory-startup --python-exit-code 1 --python test_offline_default.py -- --input-dir IN --output-dir OUT

IN holds at least one tile model named as in the shipped config's tile_metadata (e.g. minecraft_stone.obj,
with its .mtl/.png). Exit code 0 when every check holds; a JSON report is printed.
"""
import builtins
import importlib
import json
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

events = {"azure_imports": [], "connects": [], "lookups": [], "client_calls": []}
_real_import = builtins.__import__


def guarded_import(name, *args, **kwargs):
    if name == "azure" or name.startswith("azure."):
        events["azure_imports"].append(name)
        raise ImportError(f"blocked by test_offline_default: {name}")
    return _real_import(name, *args, **kwargs)


def refuse(kind):
    def _refuse(*args, **kwargs):
        events[kind].append(repr(args[:2]))
        raise OSError(f"network blocked by test_offline_default ({kind})")
    return _refuse


def cli_dirs(argv):
    tail = argv[argv.index("--") + 1:] if "--" in argv else []
    dirs = {}
    for flag in ("--input-dir", "--output-dir"):
        if flag in tail:
            dirs[flag] = tail[tail.index(flag) + 1]
    if len(dirs) != 2:
        raise SystemExit("usage: ... -- --input-dir IN --output-dir OUT")
    return dirs


def run_case(label, config_path, input_dir, output_dir):
    import tile_render
    tile_render = importlib.reload(tile_render)  # fresh CONFIG defaults for each case
    for helper in ("get_blob_service_client", "ensure_blob_container", "upload_file_to_azure"):
        original = getattr(tile_render, helper)

        def recorder(*args, _name=helper, _original=original, **kwargs):
            events["client_calls"].append(_name)
            return _original(*args, **kwargs)
        setattr(tile_render, helper, recorder)
    argv = ["blender", "--"] + (["--config", config_path] if config_path else []) + ["--input-dir", input_dir, "--output-dir", output_dir]
    before = {k: len(v) for k, v in events.items()}
    sys.argv, error = argv, None
    try:
        tile_render.run()
    except Exception as exc:  # reported, then judged per case
        error = f"{type(exc).__name__}: {exc}"
    new = {k: events[k][before[k]:] for k in events}
    zip_path = os.path.join(output_dir, tile_render.CONFIG.get("bundle_zip_filename", "tiles_bundle.zip"))
    return {
        "case": label,
        "defaults": {k: tile_render.CONFIG.get(k) for k in ("upload_to_azure", "write_local_bundle_zip", "bundle_zip_filename")},
        "error": error,
        "cloud": new,
        "no_cloud": not any(new.values()),
        "local_zip": os.path.exists(zip_path),
    }


def main():
    dirs = cli_dirs(sys.argv)
    builtins.__import__ = guarded_import
    socket.socket.connect = refuse("connects")
    socket.create_connection = refuse("connects")
    socket.getaddrinfo = refuse("lookups")
    for name in [m for m in sys.modules if m == "azure" or m.startswith("azure.")]:
        del sys.modules[name]
    shipped = run_case("shipped config", os.path.join(HERE, "tile_render_config.json"),
                       dirs["--input-dir"], os.path.join(dirs["--output-dir"], "shipped"))
    defaults = run_case("no config (script defaults)", None,
                        dirs["--input-dir"], os.path.join(dirs["--output-dir"], "defaults"))
    checks = {
        "shipped config: no azure import, socket, DNS lookup or blob client call": shipped["no_cloud"],
        "shipped config: run finished": shipped["error"] is None,
        "shipped config: local bundle zip written": shipped["local_zip"],
        "shipped config: upload off, local zip on": shipped["defaults"]["upload_to_azure"] is False and shipped["defaults"]["write_local_bundle_zip"] is True,
        "script defaults: no azure import, socket, DNS lookup or blob client call": defaults["no_cloud"],
        "script defaults: upload off, local zip on": defaults["defaults"]["upload_to_azure"] is False and defaults["defaults"]["write_local_bundle_zip"] is True,
        "script defaults: stopped only at the expected missing tile metadata": defaults["error"] is None or "missing required properties" in (defaults["error"] or ""),
    }
    ok = all(checks.values())
    print("TEST_OFFLINE_DEFAULT " + json.dumps({"ok": ok, "checks": checks, "runs": [shipped, defaults]}, indent=2, sort_keys=True))
    if not ok:
        raise SystemExit(1)


main()
