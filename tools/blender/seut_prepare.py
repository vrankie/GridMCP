"""Turn the generated ShipCompanionInterface.blend into an SEUT-ready file and optionally export it.

Run with Blender 4.5 + SEUT 1.2.1 *with* a window (SEUT operators need one):
    blender assets/ShipCompanionInterface/ShipCompanionInterface.blend --python tools/blender/seut_prepare.py -- <mod_dir> [--export] [--no-collision] [--skip-havok] [--mwmb=<MwmBuilder.exe>]

Per scene (SubtypeId = scene name) it:
  * creates SEUT's collections and moves the model into "Main", the collision boxes into "Collision"
    (skipped with --no-collision, e.g. while the Havok Content Tools are not installed);
  * sets grid size, export flags and the mod path (export goes to <mod_dir>/Models/Cubes/<large|small>);
  * replaces the local preview materials by the linked vanilla materials of SEUT's MatLib;
then saves ShipCompanionInterface_SEUT.blend next to the source and, with --export, runs SEUT's export.
"""

import os
import sys
import traceback

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MOD_DIR = os.path.abspath(argv[0]) if argv else ""
EXPORT = "--export" in argv
COLLISION = "--no-collision" not in argv
# SEUT only compiles an .mwm after the collision (.hkt) export succeeds, which needs the Havok Content Tools.
# --skip-havok runs SEUT's main FBX/XML export and Keen's MwmBuilder directly, without collision.
SKIP_HAVOK = "--skip-havok" in argv
GRID = {"SEShipMcpLarge": "large", "SEShipMcpSmall": "small"}
# MwmBuilder: --mwmb=<path>, else the community build SEUT installs into its asset folder
# (Tools/MWMBuilder, github.com/stolliemods/MWMBuilder), else Keen's official one from the Mod SDK.
# Keen's current command-line MwmBuilder crashes in ProgramContext.ProcessFile even on Keen's own models.
OFFICIAL_MWMB = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Steam", "steamapps",
                             "common", "SpaceEngineersModSDK", "Tools", "VRageEditor", "Plugins", "ModelBuilder",
                             "MwmBuilder.exe")
MWMB_ARG = next((a.split("=", 1)[1] for a in argv if a.startswith("--mwmb=")), None)


def mwmbuilder_path():
    if MWMB_ARG:
        return MWMB_ARG
    prefs = bpy.context.preferences.addons["space-engineers-utilities"].preferences
    seut_builder = os.path.join(bpy.path.abspath(prefs.asset_path), "Tools", "MWMBuilder", "MwmBuilder.exe")
    return seut_builder if os.path.isfile(seut_builder) else OFFICIAL_MWMB


def log(*a):
    print("[seut_prepare]", *a, flush=True)


def seut_module(name):
    return __import__(f"space-engineers-utilities.{name}", fromlist=["x"])


class Reporter:
    """Stands in for an operator when SEUT export functions are called directly."""
    bl_idname = "seut_prepare"

    def report(self, kind, message):
        log("report", kind, message)


def link_matlib_materials():
    prefs = bpy.context.preferences.addons["space-engineers-utilities"].preferences
    path = os.path.join(bpy.path.abspath(prefs.asset_path), "Materials", "Materials.blend")
    with bpy.data.libraries.load(path, link=True) as (src, dst):
        dst.materials = list(src.materials)
    return {m.name: m for m in bpy.data.materials if m.library is not None}


def prepare_scene(scene, linked):
    win = bpy.context.window_manager.windows[0]
    win.scene = scene
    name = scene.name
    src_main = scene.collection.children[f"Main ({name})"]
    src_col = scene.collection.children[f"Collision ({name})"]
    src_main.name, src_col.name = f"src_main_{name}", f"src_col_{name}"

    with bpy.context.temp_override(window=win, scene=scene):
        bpy.ops.scene.recreate_collections()
    scene.seut.gridScale = GRID[name]
    scene.seut.export_largeGrid = GRID[name] == "large"
    scene.seut.export_smallGrid = GRID[name] == "small"
    scene.seut.export_sbc_type = "none"  # the block definitions in mod/Data are maintained by hand
    scene.seut.export_deleteLooseFiles = "--keep-temp" not in argv

    cols = seut_module("seut_collections")
    found = cols.get_collections(scene)
    main = found["main"][0]
    for obj in list(src_main.objects):
        main.objects.link(obj)
        src_main.objects.unlink(obj)

    if COLLISION:
        hkt = cols.create_seut_collection(scene, "hkt", ref_col=main)
        for obj in list(src_col.objects):
            hkt.objects.link(obj)
            src_col.objects.unlink(obj)
    else:
        for obj in list(src_col.objects):
            bpy.data.objects.remove(obj)
    bpy.data.collections.remove(src_main)
    bpy.data.collections.remove(src_col)

    # Vanilla materials: point every slot at the linked MatLib material of the same name
    for obj in main.objects:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            if slot.material and slot.material.library is None and slot.material.name in linked:
                slot.material = linked[slot.material.name]

    if MOD_DIR:
        scene.seut.mod_path = MOD_DIR + "\\"
    log(name, "grid", scene.seut.gridScale, "export path", scene.seut.export_exportPath,
        "main objs", len(main.objects))


def run():
    try:
        linked = link_matlib_materials()
        log("linked materials", sorted(linked))
        for scene in list(bpy.data.scenes):
            if scene.name in GRID:
                prepare_scene(scene, linked)
        for m in list(bpy.data.materials):
            if m.library is None and m.users == 0:
                bpy.data.materials.remove(m)

        src = bpy.data.filepath
        out = os.path.join(os.path.dirname(src), "ShipCompanionInterface_SEUT.blend")
        bpy.ops.wm.save_as_mainfile(filepath=out)
        log("saved", out)

        if EXPORT:
            mwmb = mwmbuilder_path()
            bpy.context.preferences.addons["space-engineers-utilities"].preferences.mwmb_path = mwmb
            log("mwmbuilder", mwmb, os.path.isfile(mwmb))
            win = bpy.context.window_manager.windows[0]
            for scene in bpy.data.scenes:
                if scene.name not in GRID:
                    continue
                win.scene = scene
                area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
                with bpy.context.temp_override(window=win, area=area, scene=scene):
                    if SKIP_HAVOK:
                        ex = seut_module("export.seut_ot_export")
                        ctx = bpy.context
                        op = Reporter()
                        result = ex.export_main(op, ctx)
                        if result != {"CANCELLED"}:
                            ex.export_mwm(op, ctx)
                    else:
                        result = bpy.ops.scene.export()
                log("export", scene.name, result)
    except Exception:
        traceback.print_exc()
    finally:
        bpy.ops.wm.quit_blender()


bpy.app.timers.register(run, first_interval=2.0)
