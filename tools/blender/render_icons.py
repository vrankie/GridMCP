"""Render the block icons in the style of the current vanilla Space Engineers icons.

Run with Blender 4.5 + SEUT on the SEUT-prepared file (linked vanilla MatLib materials and textures):
    blender --background assets/ShipCompanionInterface/ShipCompanionInterface_SEUT.blend \
        --python tools/blender/render_icons.py -- <output_dir> [--paint=R,G,B] [--size=512] [--emit=2] [--exposure=-0.3]

Writes <output_dir>/<SubtypeId>_raw.png per block scene: transparent background, three-quarter view from the
front right, slightly from above, with a long lens like the vanilla icons. tools/blender/finish_icons.py crops and
scales them to 128 x 128; texconv (SEUT's icon preset) turns those into the BC7 .dds icons used by the mod.
"""

import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0] if argv else ".")
PAINT = next((tuple(float(v) for v in a.split("=", 1)[1].split(",")) for a in argv if a.startswith("--paint=")),
             (0.36, 0.36, 0.37))
EMIT = next((float(a.split("=", 1)[1]) for a in argv if a.startswith("--emit=")), 2.0)
EXPOSURE = next((float(a.split("=", 1)[1]) for a in argv if a.startswith("--exposure=")), -0.3)
SIZE = next((int(a.split("=", 1)[1]) for a in argv if a.startswith("--size=")), 512)
CELL = {"SEShipMcpLarge": 2.5, "SEShipMcpSmall": 0.5}
os.makedirs(OUT, exist_ok=True)


def look_at(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def icon_emissive():
    """The game tints the Emissive material by block state; vanilla icons show it lit (green)."""
    mat = bpy.data.materials.get("IconEmissive") or bpy.data.materials.new("IconEmissive")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.05, 0.6, 0.12, 1)
    bsdf.inputs["Emission Color"].default_value = (0.1, 1.0, 0.25, 1)
    bsdf.inputs["Emission Strength"].default_value = EMIT
    return mat


def render(scene):
    cell = CELL[scene.name]
    glow = icon_emissive()
    for obj in scene.objects:
        if obj.type == "MESH":
            for slot in obj.material_slots:
                if slot.material and slot.material.name == "Emissive":
                    slot.link = "OBJECT"
                    slot.material = glow
    for col in scene.collection.children_recursive:
        if col.name.startswith("Collision"):
            col.hide_render = True

    vl = scene.view_layers[0]
    if "Paint Color" in vl:
        vl["Paint Color"] = PAINT

    engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = EXPOSURE

    world = bpy.data.worlds.new(f"IconWorld_{scene.name}")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.55, 0.57, 0.6, 1.0)
    bg.inputs["Strength"].default_value = 0.35
    scene.world = world

    rig = bpy.data.collections.new(f"IconRig_{scene.name}")
    scene.collection.children.link(rig)

    def sun(name, energy, direction, color=(1.0, 1.0, 1.0)):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy = energy
        ld.color = color
        ld.angle = math.radians(8)
        ob = bpy.data.objects.new(name, ld)
        ob.location = Vector(direction) * 10
        look_at(ob, (0, 0, 0))
        rig.objects.link(ob)

    # Top-front key, soft fill from the left, cool rim from behind (as in the vanilla icons)
    sun("Key", 3.2, (0.35, -0.8, 1.0))
    sun("Fill", 1.2, (-1.0, -0.6, 0.2), (0.95, 0.97, 1.0))
    sun("Rim", 1.5, (0.6, 1.0, 0.4), (0.9, 0.95, 1.0))

    cam_data = bpy.data.cameras.new("IconCam")
    cam_data.lens = 135  # long lens: little perspective distortion
    cam = bpy.data.objects.new("IconCam", cam_data)
    rig.objects.link(cam)
    direction = Vector((0.55, -1.0, 0.36)).normalized()
    cam.location = direction * cell * 9.0
    look_at(cam, (0, 0, 0))
    cam_data.clip_end = cell * 40
    scene.camera = cam

    scene.render.filepath = os.path.join(OUT, f"{scene.name}_raw.png")
    bpy.ops.render.render(write_still=True, scene=scene.name)
    print("[render_icons] wrote", scene.render.filepath, flush=True)


for sc in bpy.data.scenes:
    if sc.name in CELL:
        render(sc)
