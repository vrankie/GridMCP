"""Build the Ship Companion Interface block models in Blender.

Run headless:
    blender --background --factory-startup --python tools/blender/build_ship_companion_interface.py -- <output_dir> [--render]

Produces <output_dir>/ShipCompanionInterface.blend with one scene per block subtype
(SEShipMcpLarge, SEShipMcpSmall), each holding a "Main" and a "Collision" collection,
plus one FBX per subtype and optional preview renders.

Conventions (SEUT / Space Engineers):
  * 1 Blender unit = 1 m. Large grid cell = 2.5 m, small grid cell = 0.5 m, block centred on origin.
  * Front = -Y, Up = +Z. The large console stands on its Bottom face and faces Front.
    The small panel mounts on its Front face (the wall) and faces Back (+Y).
  * Material names match vanilla Space Engineers materials so SEUT can link them to the MatLib:
    PaintedMetal_Colorable (paintable armour), PaintedMetal_VeryDark, BlackMetal and Emissive
    (the game tints Emissive by block state: working, off, damaged).
  * The empty "dummy_detector_terminal_<n>" is the interaction volume: aiming at it and pressing
    the use key opens the block's terminal. Name and "highlight" property follow Keen's own
    ProgrammingBlock.FBX in the Mod SDK (OriginalContent/Models/Cubes/large).
"""

import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

# --------------------------------------------------------------------------------------
# Arguments
# --------------------------------------------------------------------------------------
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT_DIR = os.path.abspath(argv[0] if argv else os.path.join(os.getcwd(), "ShipCompanionInterface"))
RENDER = "--render" in argv
# Keep the parts as separate objects (for tools/blender/check_zfighting.py); the export needs them merged.
MERGE = "--no-merge" not in argv
os.makedirs(OUT_DIR, exist_ok=True)

# --------------------------------------------------------------------------------------
# Materials (names = vanilla SE material names; node setup is only for previews)
# --------------------------------------------------------------------------------------
MAT_SPECS = {
    "PaintedMetal_Colorable": dict(color=(0.6, 0.62, 0.64), metal=0.15, rough=0.5),
    "PaintedMetal_Darker": dict(color=(0.07, 0.072, 0.075), metal=0.55, rough=0.5),
    "PaintedMetal_Yellow": dict(color=(0.85, 0.6, 0.04), metal=0.3, rough=0.5),
    "Metal_Dull": dict(color=(0.3, 0.3, 0.31), metal=0.9, rough=0.45),
    "Chrome": dict(color=(0.8, 0.8, 0.82), metal=1.0, rough=0.12),
    "Rubber": dict(color=(0.025, 0.025, 0.025), metal=0.0, rough=0.8),
    "BlackMattePlastic": dict(color=(0.03, 0.03, 0.032), metal=0.0, rough=0.65),
    "PaintedMetal_VeryDark": dict(color=(0.035, 0.037, 0.04), metal=0.6, rough=0.38),
    # Only the screen glass uses this one: the game highlights a section's whole material part, so the
    # highlighted screen must not share its material with other geometry (Keen does the same).
    "PaintedMetalScratched_VeryDark": dict(color=(0.03, 0.032, 0.036), metal=0.6, rough=0.3),
    "BlackMetal": dict(color=(0.13, 0.135, 0.14), metal=0.85, rough=0.32),
    "Emissive": dict(color=(0.1, 1.0, 0.35), metal=0.0, rough=0.3, emit=6.0),
}


def get_mat(name):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    spec = MAT_SPECS[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*spec["color"], 1.0)
    bsdf.inputs["Metallic"].default_value = spec["metal"]
    bsdf.inputs["Roughness"].default_value = spec["rough"]
    if spec.get("emit"):
        bsdf.inputs["Emission Color"].default_value = (*spec["color"], 1.0)
        bsdf.inputs["Emission Strength"].default_value = spec["emit"]
    mat.diffuse_color = (*spec["color"], 1.0)
    return mat


# --------------------------------------------------------------------------------------
# Mesh helpers
# --------------------------------------------------------------------------------------
UV_SCALE = 0.4  # UV units per metre: tiling SE textures repeat about every 2.5 m


def box_uv(bm):
    """Per-face planar projection along the dominant normal axis (cheap box mapping)."""
    uv = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        a, b = [(1, 2), (0, 2), (0, 1)][ax]
        for loop in face.loops:
            co = loop.vert.co
            loop[uv].uv = (co[a] * UV_SCALE, co[b] * UV_SCALE)


def bevel_all(bm, width, segments=1):
    if width <= 0:
        return
    bmesh.ops.bevel(
        bm,
        geom=[e for e in bm.edges if len(e.link_faces) != 2 or e.calc_face_angle(0.0) > 0.2],
        offset=width,
        offset_type="OFFSET",
        segments=segments,
        profile=0.5,
        affect="EDGES",
        clamp_overlap=True,
    )


def signed_volume(bm):
    volume = 0.0
    for face in bm.faces:
        v = [loop.vert.co for loop in face.loops]
        for i in range(1, len(v) - 1):
            volume += v[0].dot(v[i].cross(v[i + 1])) / 6
    return volume


def orient_outward(bm):
    """recalc_face_normals can leave a closed part inside out; Space Engineers draws only front faces,
    so check the enclosed volume and flip the part when it is negative."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if all(edge.is_manifold for edge in bm.edges) and signed_volume(bm) < 0:
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))


def finish(name, bm, mat, coll, bevel=0.0, matrix=None, segments=1):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bevel_all(bm, bevel, segments)
    if matrix is not None:
        bm.transform(matrix)
    orient_outward(bm)
    box_uv(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(get_mat(mat))
    for p in me.polygons:
        p.use_smooth = False
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    return obj


def box(name, size, loc, mat, coll, bevel=0.0, frame=None, segments=1):
    """Axis-aligned box of `size` at `loc` in local frame `frame` (a Matrix)."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.transform(Matrix.Diagonal((*size, 1.0)))
    bevel_all(bm, min(bevel, min(size) * 0.45), segments)
    m = Matrix.Translation(loc)
    if frame is not None:
        m = frame @ m
    return finish(name, bm, mat, coll, 0.0, m)


def cylinder(name, radius, depth, loc, mat, coll, axis="Z", segs=16, bevel=0.0, frame=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=radius, radius2=radius, depth=depth)
    bevel_all_cap(bm, min(bevel, depth * 0.4, radius * 0.4))
    rot = {
        "Z": Matrix.Identity(4),
        "X": Matrix.Rotation(math.radians(90), 4, "Y"),
        "Y": Matrix.Rotation(math.radians(90), 4, "X"),
    }[axis]
    m = Matrix.Translation(loc) @ rot
    if frame is not None:
        m = frame @ m
    return finish(name, bm, mat, coll, 0.0, m)


def bevel_all_cap(bm, width):
    """Bevel only the cap rims of a cylinder (edges between cap and side faces)."""
    if width <= 0:
        return
    rims = [e for e in bm.edges if len(e.link_faces) == 2
            and abs(e.link_faces[0].normal.dot(e.link_faces[1].normal)) < 0.5]
    bmesh.ops.bevel(bm, geom=rims, offset=width, offset_type="OFFSET", segments=1,
                    profile=0.5, affect="EDGES", clamp_overlap=True)


def ring(name, r_out, r_in, depth, loc, mat, coll, segs=24, frame=None):
    bm = bmesh.new()
    outer = bmesh.ops.create_circle(bm, cap_ends=False, segments=segs, radius=r_out)["verts"]
    inner = bmesh.ops.create_circle(bm, cap_ends=False, segments=segs, radius=r_in)["verts"]
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((outer[i], outer[j], inner[j], inner[i]))
    bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, -depth / 2))
    ext = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
    bmesh.ops.translate(bm, verts=[v for v in ext["geom"] if isinstance(v, bmesh.types.BMVert)],
                        vec=(0, 0, depth))
    m = Matrix.Translation(loc)
    if frame is not None:
        m = frame @ m
    return finish(name, bm, mat, coll, 0.0, m)


def offset_polygon(pts, d):
    """Miter offset of a counter-clockwise (y, z) polygon outward by d."""
    n = len(pts)
    out = []
    for i in range(n):
        p0, p1, p2 = Vector(pts[i - 1]), Vector(pts[i]), Vector(pts[(i + 1) % n])
        e1 = (p1 - p0).normalized()
        e2 = (p2 - p1).normalized()
        n1 = Vector((e1.y, -e1.x))
        n2 = Vector((e2.y, -e2.x))
        bis = (n1 + n2)
        if bis.length < 1e-6:
            bis = n1
        bis.normalize()
        scale = d / max(bis.dot(n1), 0.25)
        out.append(tuple(p1 + bis * scale))
    return out


def prism(name, profile_yz, x0, x1, mat, coll, bevel=0.0, matrix=None):
    """Extrude a (y, z) side-profile polygon along X from x0 to x1."""
    bm = bmesh.new()
    a = [bm.verts.new((x0, y, z)) for y, z in profile_yz]
    b = [bm.verts.new((x1, y, z)) for y, z in profile_yz]
    bm.faces.new(a)
    bm.faces.new(list(reversed(b)))
    n = len(a)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    return finish(name, bm, mat, coll, bevel, matrix)


def slope_frame(p0, p1, x=0.0, base=None):
    """Frame on a slope from p0 to p1 (y, z): local Y along the slope, local Z outward (front-up)."""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    ang = math.atan2(d.y, d.x)  # angle above horizontal, measured from +Y
    mid = (p0 + p1) / 2
    m = Matrix.Translation((x, mid.x, mid.y)) @ Matrix.Rotation(ang, 4, "X")
    if base is not None:
        m = base @ m
    return m, d.length


def add_empty(name, coll, matrix, display="CUBE", size=0.5, highlight=None):
    """Dummy (empty). Keen's own models name the terminal dummy "dummy_detector_terminal_<n>" and give it
    a "highlight" custom property naming the mesh that lights up when the player aims at it."""
    e = bpy.data.objects.new(name, None)
    if highlight:
        e["highlight"] = highlight
    e.empty_display_type = display
    e.empty_display_size = size
    e.matrix_basis = matrix
    coll.objects.link(e)
    return e


def new_scene(name, reuse=None):
    scene = reuse or bpy.data.scenes.new(name)
    scene.name = name
    main = bpy.data.collections.new(f"Main ({name})")
    col = bpy.data.collections.new(f"Collision ({name})")
    scene.collection.children.link(main)
    scene.collection.children.link(col)
    scene.unit_settings.system = "METRIC"
    return scene, main, col


# --------------------------------------------------------------------------------------
# Large grid: full airtight cube with a terminal bay on the front (2.5 m cell, mounts on all sides)
# --------------------------------------------------------------------------------------
H = 1.25  # half of the large grid cell


def face_frame(right, up, normal, h=H):
    """Local frame on a cube face: local X right, local Y up, local Z outward; origin on the face plane."""
    r, u, n = Vector(right), Vector(up), Vector(normal)
    m = Matrix((r, u, n)).transposed().to_4x4()
    m.translation = n * h
    return m


def octagon(cx, cy, hw, hh, c):
    return [(cx - hw + c, cy - hh), (cx + hw - c, cy - hh), (cx + hw, cy - hh + c), (cx + hw, cy + hh - c),
            (cx + hw - c, cy + hh), (cx - hw + c, cy + hh), (cx - hw, cy + hh - c), (cx - hw, cy - hh + c)]


def poly_prism(name, pts, z0, z1, mat, coll, frame=None, bevel=0.0, segments=1):
    """Extrude an (x, y) polygon along local Z from z0 to z1."""
    bm = bmesh.new()
    a = [bm.verts.new((x, y, z0)) for x, y in pts]
    b = [bm.verts.new((x, y, z1)) for x, y in pts]
    bm.faces.new(list(reversed(a)))
    bm.faces.new(b)
    for i in range(len(a)):
        j = (i + 1) % len(a)
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bevel_all(bm, bevel, segments)
    return finish(name, bm, mat, coll, 0.0, frame)


def ring_poly(name, outer, inner, z0, z1, mat, coll, frame=None, bevel=0.0):
    """Plate with a hole: outer and inner loops have the same vertex count, extruded along local Z."""
    bm = bmesh.new()
    o0 = [bm.verts.new((x, y, z0)) for x, y in outer]
    o1 = [bm.verts.new((x, y, z1)) for x, y in outer]
    i0 = [bm.verts.new((x, y, z0)) for x, y in inner]
    i1 = [bm.verts.new((x, y, z1)) for x, y in inner]
    n = len(outer)
    for k in range(n):
        j = (k + 1) % n
        bm.faces.new((o1[k], o1[j], i1[j], i1[k]))
        bm.faces.new((i0[k], i0[j], o0[j], o0[k]))
        bm.faces.new((o0[k], o0[j], o1[j], o1[k]))
        bm.faces.new((i1[k], i1[j], i0[j], i0[k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bevel_all(bm, bevel)
    return finish(name, bm, mat, coll, 0.0, frame)


def cable(name, points, radius, mat, coll, frame):
    """Smooth cable through `points` (local frame), converted to a mesh."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 1
    cu.resolution_u = 8
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(points) - 1)
    for bp, p in zip(sp.bezier_points, points):
        bp.co = frame @ Vector(p)
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    cu.use_fill_caps = True
    tmp = bpy.data.objects.new(name + "_curve", cu)
    coll.objects.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp)
    bpy.data.curves.remove(cu)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    return finish(name, bm, mat, coll)


def bolt(name, x, y, coll, frame, r=0.022, surface=-0.004, lift=0.004):
    """Hex bolt whose head stands `lift` proud of the surface it sits on, so the two never share a plane."""
    depth = 0.02 if r > 0.01 else 0.008
    top = surface + lift
    return cylinder(name, r, depth, (x, y, top - depth / 2), "Metal_Dull", coll, segs=6,
                    bevel=min(0.005, r * 0.3), frame=frame)


def side_face(p, fr, coll):
    """Paintable side: two panels with a seam, a raised plate, a small vent and a light strip."""
    box(f"{p}PanelLow", (1.736, 0.896, 0.06), (0, -0.62, -0.045), "PaintedMetal_Colorable", coll, 0.012, fr)
    box(f"{p}PanelUp", (1.736, 1.196, 0.06), (0, 0.468, -0.045), "PaintedMetal_Colorable", coll, 0.012, fr)
    box(f"{p}Raised", (1.2, 0.86, 0.026), (0, 0.5, -0.017), "PaintedMetal_Colorable", coll, 0.02, fr, segments=2)
    box(f"{p}VentInset", (1.0, 0.16, 0.01), (0, -0.45, -0.011), "PaintedMetal_Darker", coll, 0.003, fr)
    for k in range(5):
        box(f"{p}VentSlat{k}", (0.96, 0.018, 0.012), (0, -0.51 + 0.03 * k, -0.006), "BlackMetal", coll, 0.004, fr)
    box(f"{p}Light", (0.4, 0.022, 0.006), (0, 1.0, -0.011), "Emissive", coll, 0, fr)
    for i, (x, y) in enumerate([(-0.8, -1.0), (0.8, -1.0), (-0.8, -0.24), (0.8, -0.24),
                                (-0.54, 0.13), (0.54, 0.13), (-0.54, 0.87), (0.54, 0.87)]):
        bolt(f"{p}Bolt{i}", x, y, coll, fr, surface=-0.004 if abs(x) < 0.6 else -0.015)


def cap_face(p, fr, coll):
    """Top or bottom: four plates around a central service hatch."""
    for i, (sx, sy) in enumerate([(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        box(f"{p}Plate{i}", (1.042, 1.042, 0.06), (sx * 0.545, sy * 0.545, -0.045), "PaintedMetal_Colorable",
            coll, 0.012, fr)
        bolt(f"{p}Bolt{i}", sx * 0.95, sy * 0.95, coll, fr, surface=-0.015)
    cylinder(f"{p}Hatch", 0.3, 0.032, (0, 0, -0.024), "PaintedMetal_Darker", coll, segs=32, bevel=0.01, frame=fr)
    cylinder(f"{p}HatchLid", 0.22, 0.008, (0, 0, -0.006), "PaintedMetal_Colorable", coll, segs=32, bevel=0.003,
             frame=fr)
    for k in range(6):
        a = k * math.pi / 3
        bolt(f"{p}HatchBolt{k}", 0.26 * math.cos(a), 0.26 * math.sin(a), coll, fr, r=0.014, surface=-0.008)


def front_face(fr, coll):
    """The player-facing side: a recessed bay with the companion terminal."""
    cy = -0.125                    # bay centre height
    opening = octagon(0, cy, 0.55, 0.575, 0.16)
    bezel_out = octagon(0, cy, 0.70, 0.75, 0.24)
    edge = octagon(0, 0, 0.87, 1.07, 0.02)

    # Face plate, bezel and bay walls
    ring_poly("FacePlate", edge, bezel_out, -0.075, -0.015, "PaintedMetal_Colorable", coll, fr, 0.01)
    ring_poly("Bezel", bezel_out, opening, -0.065, -0.004, "PaintedMetal_Darker", coll, fr, 0.012)
    # The bay wall sits 1 cm behind the bezel's inner edge, so their walls never share a plane.
    ring_poly("BayWall", octagon(0, cy, 0.60, 0.625, 0.173), octagon(0, cy, 0.56, 0.585, 0.163), -0.30, -0.05,
              "BlackMetal", coll, fr)
    for i, (x, y) in enumerate(opening):
        nx, ny = opening[(i + 1) % 8]
        mx, my = (x + nx) / 2, (y + ny) / 2
        if i % 2 == 1:  # diagonal edges: bolts on the bezel
            d = Vector((mx, my - cy)).normalized() * 0.08
            bolt(f"BezelBolt{i}", mx + d.x, my + d.y, coll, fr, r=0.018, surface=-0.004)

    # Header: raised plate with vent holes and a hazard stripe
    box("Header", (1.1, 0.34, 0.034), (0, 0.84, -0.023), "PaintedMetal_Colorable", coll, 0.015, fr, segments=2)
    for r in range(3):
        for c in range(15):
            cylinder(f"VentHole{r}_{c}", 0.011, 0.004, (-0.35 + c * 0.05 + (r % 2) * 0.025, 0.95 - r * 0.04, -0.004),
                     "PaintedMetal_VeryDark", coll, segs=8, frame=fr)
    box("HazardBase", (0.62, 0.06, 0.004), (0, 0.75, -0.005), "PaintedMetal_Yellow", coll, 0, fr)
    for k in range(8):
        x0 = -0.27 + k * 0.07
        poly_prism(f"HazardStripe{k}", [(x0, 0.722), (x0 + 0.035, 0.722), (x0 + 0.06, 0.778), (x0 + 0.025, 0.778)],
                   -0.004, -0.001, "PaintedMetal_VeryDark", coll, fr)
    for sx in (-1, 1):
        box(f"Latch{sx}", (0.12, 0.12, 0.047), (sx * 0.32, 0.64, -0.0315), "PaintedMetal_Darker", coll, 0.012, fr)
        box(f"LatchTab{sx}", (0.07, 0.035, 0.008), (sx * 0.32, 0.6, -0.005), "PaintedMetal_Yellow", coll, 0.002, fr)

    # Side strips beside the bezel
    for sx in (-1, 1):
        box(f"SideRib{sx}", (0.1, 1.1, 0.034), (sx * 0.8, -0.12, -0.023), "PaintedMetal_Colorable", coll, 0.015, fr,
            segments=2)
        for k, y in enumerate((-0.6, -0.12, 0.36)):
            bolt(f"SideRibBolt{sx}_{k}", sx * 0.8, y, coll, fr, r=0.016, surface=-0.006)
        for k in range(3):
            box(f"SideLed{sx}_{k}", (0.03, 0.018, 0.005), (sx * 0.8, 0.5 - 0.035 * k, -0.0055), "Emissive", coll, 0, fr)

    # Kick strip: status light bars in dark slots
    for sx in (-1, 1):
        box(f"KickSlot{sx}", (0.42, 0.08, 0.012), (sx * 0.38, -0.975, -0.012), "PaintedMetal_Darker", coll, 0.004, fr)
        box(f"KickLight{sx}", (0.38, 0.04, 0.006), (sx * 0.38, -0.975, -0.004), "Emissive", coll, 0, fr)
    for i, (x, y) in enumerate([(-0.8, -1.0), (0.8, -1.0), (-0.8, 1.0), (0.8, 1.0)]):
        bolt(f"FaceBolt{i}", x, y, coll, fr, surface=-0.015)

    # Inside the bay: pistons and a cross pipe
    for sx in (-1, 1):
        x = sx * 0.485
        cylinder(f"PistonRod{sx}", 0.018, 0.8, (x, -0.15, -0.22), "Chrome", coll, axis="Y", segs=12, frame=fr)
        cylinder(f"PistonSleeve{sx}", 0.035, 0.32, (x, -0.48, -0.22), "BlackMetal", coll, axis="Y", segs=12,
                 bevel=0.006, frame=fr)
        for k, y in enumerate((-0.64, 0.27)):
            box(f"PistonMount{sx}_{k}", (0.07, 0.06, 0.115), (x, y, -0.2375), "PaintedMetal_Darker", coll, 0.01, fr)
    cylinder("BayPipe", 0.028, 1.06, (0, 0.38, -0.25), "BlackMetal", coll, axis="X", segs=12, frame=fr)
    for x in (-0.2, 0.2):
        ring(f"BayPipeClamp{x:+.1f}", 0.036, 0.026, 0.03, (0, 0, 0), "PaintedMetal_Darker", coll, segs=12,
             frame=fr @ Matrix.Translation((x, 0.38, -0.25)) @ Matrix.Rotation(math.pi / 2, 4, "Y"))

    # Terminal module
    mcy = -0.15
    poly_prism("Module", octagon(0, mcy, 0.40, 0.46, 0.1), -0.30, -0.16, "PaintedMetal_Darker", coll, fr, 0.012)
    poly_prism("ModuleFace", octagon(0, mcy, 0.37, 0.43, 0.085), -0.16, -0.15, "BlackMetal", coll, fr, 0.004)
    sy = 0.05
    cylinder("ScreenBezel", 0.25, 0.03, (0, sy, -0.135), "PaintedMetal_Darker", coll, segs=40, bevel=0.008, frame=fr)
    ring("ScreenRing", 0.238, 0.212, 0.01, (0, sy, -0.117), "Emissive", coll, segs=40, frame=fr)
    # "_section" in the name makes MwmBuilder keep the mesh as a section the game can highlight.
    cylinder("ScreenGlass_section_1", 0.21, 0.006, (0, sy, -0.119), "PaintedMetalScratched_VeryDark", coll, segs=40,
             frame=fr)
    ring("UI_Ring", 0.14, 0.128, 0.002, (0, sy, -0.114), "Emissive", coll, segs=40, frame=fr)
    ring("UI_Inner", 0.075, 0.066, 0.002, (0, sy, -0.114), "Emissive", coll, segs=32, frame=fr)
    cylinder("UI_Dot", 0.028, 0.002, (0, sy, -0.114), "Emissive", coll, segs=16, frame=fr)
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        m = fr @ Matrix.Translation((0.17 * math.cos(a), sy + 0.17 * math.sin(a), -0.114)) @ \
            Matrix.Rotation(a, 4, "Z")
        box(f"UI_Tick{k}", (0.04, 0.008, 0.002), (0, 0, 0), "Emissive", coll, 0, m)
    for k in range(4):  # status LEDs left of the screen
        box(f"ModuleLed{k}", (0.03, 0.022, 0.006), (-0.31, 0.17 - 0.05 * k, -0.148), "Emissive", coll, 0, fr)
    for k in range(4):  # buttons right of the screen
        box(f"ModuleButton{k}", (0.035, 0.03, 0.012), (0.31, 0.17 - 0.05 * k, -0.146), "Rubber", coll, 0.004, fr)
    # Keypad and connector below the screen
    box("KeypadPlate", (0.26, 0.17, 0.01), (0.2, -0.37, -0.147), "BlackMetal", coll, 0.004, fr)
    for r in range(3):
        for c in range(4):
            box(f"Key{r}{c}", (0.048, 0.04, 0.014), (0.11 + c * 0.06, -0.425 + r * 0.055, -0.14),
                "BlackMattePlastic", coll, 0.004, fr)
    box("WarnPlate", (0.2, 0.05, 0.006), (-0.2, -0.33, -0.148), "PaintedMetal_Yellow", coll, 0.002, fr)
    for k in range(3):
        box(f"StatusBar{k}", (0.2 - 0.05 * k, 0.014, 0.004), (-0.2 - 0.025 * k, -0.39 - 0.03 * k, -0.149),
            "Emissive", coll, 0, fr)
    box("Connector", (0.18, 0.08, 0.05), (0, -0.53, -0.14), "BlackMetal", coll, 0.01, fr)
    # Cables from the screen bezel, sagging forward and fanning out into the connector
    for k, (xs, xm, xe) in enumerate(((-0.09, -0.15, -0.05), (0.0, -0.02, 0.0), (0.09, 0.07, 0.05))):
        cable(f"Cable{k}", [(xs, sy - 0.235, -0.14), (xm, -0.3, -0.1), (xe * 1.4, -0.42, -0.105),
                            (xe, -0.5, -0.13)],
              0.008, "Rubber" if k != 1 else "BlackMetal", coll, fr)

    # Terminal interaction volume: a box that stays inside the octagonal bay opening (the game draws it only
    # when it cannot find the highlight section).
    return fr @ Matrix.Translation((0, cy, -0.15)) @ Matrix.Diagonal((0.92, 0.97, 0.28, 1.0))


def build_large(reuse=None):
    """Full, airtight 2.5 m cube. Sides, top and bottom are lightly detailed; the front carries the terminal."""
    scene, main, colc = new_scene("SEShipMcpLarge", reuse)
    a, c = H - 0.38, 0.12

    # Core: recessed at the front for the terminal bay
    # (kept inside the chamfered corner pillars: x + y must stay below 2.38)
    box("Core", (2.30, 2.10, 2.30), (0, 0.10, 0), "PaintedMetal_VeryDark", main)

    # Vertical corner pillars and corner caps (chamfered octagonal corners)
    corner = [(a, a), (H, a), (H, H - c), (H - c, H), (a, H)]
    for sx in (-1, 1):
        for sy in (-1, 1):
            pts = [(sx * x, sy * y) for x, y in corner]
            tag = f"{'R' if sx > 0 else 'L'}{'B' if sy > 0 else 'F'}"
            poly_prism(f"Pillar{tag}Low", pts, -H + 0.2, -0.17, "PaintedMetal_Colorable", main, bevel=0.012)
            poly_prism(f"Pillar{tag}Up", pts, -0.13, H - 0.2, "PaintedMetal_Colorable", main, bevel=0.012)
            poly_prism(f"Pillar{tag}Groove", [(sx * x * 0.985, sy * y * 0.985) for x, y in corner], -0.17, -0.13,
                       "PaintedMetal_Darker", main)
            for z0, z1 in ((H - 0.2, H), (-H, -H + 0.2)):
                poly_prism(f"Cap{tag}{'Top' if z0 > 0 else 'Bot'}", pts, z0, z1, "PaintedMetal_Darker", main,
                           bevel=0.03)
            for z in (-0.9, 0.7):
                bolt(f"PillarBolt{tag}{z:+.1f}", 0, 0, main,
                     Matrix.Translation((sx * (H - c / 2 - 0.005), sy * (H - c / 2 - 0.005), z)) @
                     Matrix.Rotation(math.atan2(sy, sx) - math.pi / 2, 4, "Z") @
                     Matrix.Rotation(-math.pi / 2, 4, "X"), r=0.018, surface=-0.004)

    # Horizontal edge rails
    L = 2 * a
    for sz in (-1, 1):
        for s in (-1, 1):
            box(f"RailX{s}{sz}", (L, 0.18, 0.18), (0, s * (H - 0.09), sz * (H - 0.09)), "PaintedMetal_Colorable",
                main, bevel=0.035, segments=2)
            box(f"RailY{s}{sz}", (0.18, L, 0.18), (s * (H - 0.09), 0, sz * (H - 0.09)), "PaintedMetal_Colorable",
                main, bevel=0.035, segments=2)

    # Faces
    side_face("Right", face_frame((0, 1, 0), (0, 0, 1), (1, 0, 0)), main)
    side_face("Left", face_frame((0, -1, 0), (0, 0, 1), (-1, 0, 0)), main)
    side_face("Back", face_frame((-1, 0, 0), (0, 0, 1), (0, 1, 0)), main)
    cap_face("Top", face_frame((1, 0, 0), (0, 1, 0), (0, 0, 1)), main)
    cap_face("Bottom", face_frame((1, 0, 0), (0, -1, 0), (0, 0, -1)), main)
    term = front_face(face_frame((1, 0, 0), (0, 0, 1), (0, -1, 0)), main)

    # Collision: the whole cell
    box("Col_Cube", (2.5, 2.5, 2.5), (0, 0, 0), "BlackMetal", colc)

    add_empty("dummy_detector_terminal_1", main, term, highlight="ScreenGlass_section_1")
    return scene


# --------------------------------------------------------------------------------------
# Small grid: full airtight cube with a terminal bay on the front (0.5 m cell, mounts on all sides)
# --------------------------------------------------------------------------------------
HS = 0.25  # half of the small grid cell


def small_side(p, fr, coll):
    """Paintable side: one panel with a raised plate, a small vent and two bolts."""
    box(f"{p}Panel", (0.336, 0.406, 0.016), (0, 0, -0.013), "PaintedMetal_Colorable", coll, 0.004, fr)
    box(f"{p}Raised", (0.22, 0.17, 0.007), (0, 0.07, -0.0055), "PaintedMetal_Colorable", coll, 0.003, fr,
        segments=2)
    box(f"{p}VentInset", (0.18, 0.05, 0.004), (0, -0.11, -0.0045), "PaintedMetal_Darker", coll, 0.001, fr)
    for k in range(3):
        box(f"{p}VentSlat{k}", (0.17, 0.007, 0.004), (0, -0.125 + 0.015 * k, -0.002), "BlackMetal", coll, 0.0015,
            fr)
    box(f"{p}Light", (0.08, 0.006, 0.004), (0, 0.18, -0.004), "Emissive", coll, 0, fr)
    for i, (x, y) in enumerate([(-0.145, -0.18), (0.145, -0.18), (-0.145, 0.18), (0.145, 0.18)]):
        bolt(f"{p}Bolt{i}", x, y, coll, fr, r=0.007, surface=-0.005, lift=0.002)


def small_cap(p, fr, coll):
    for i, (sx, sy) in enumerate([(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        box(f"{p}Plate{i}", (0.196, 0.196, 0.016), (sx * 0.104, sy * 0.104, -0.013), "PaintedMetal_Colorable",
            coll, 0.004, fr)
    cylinder(f"{p}Hatch", 0.06, 0.01, (0, 0, -0.007), "PaintedMetal_Darker", coll, segs=24, bevel=0.002, frame=fr)
    cylinder(f"{p}HatchLid", 0.045, 0.003, (0, 0, -0.0005), "PaintedMetal_Colorable", coll, segs=24, bevel=0.001,
             frame=fr)


def small_front(fr, coll):
    cy = -0.02
    opening = octagon(0, cy, 0.115, 0.125, 0.035)
    bezel_out = octagon(0, cy, 0.145, 0.16, 0.05)
    edge = octagon(0, 0, 0.17, 0.205, 0.004)
    ring_poly("FacePlate", edge, bezel_out, -0.021, -0.005, "PaintedMetal_Colorable", coll, fr, 0.003)
    ring_poly("Bezel", bezel_out, opening, -0.02, 0.0, "PaintedMetal_Darker", coll, fr, 0.004)
    ring_poly("BayWall", octagon(0, cy, 0.13, 0.14, 0.04), octagon(0, cy, 0.12, 0.13, 0.036), -0.07, -0.015,
              "BlackMetal", coll, fr)

    # Header: vent holes and hazard stripe; kick strip: status light bars
    for r in range(2):
        for c in range(9):
            cylinder(f"VentHole{r}_{c}", 0.0035, 0.002, (-0.064 + c * 0.016 + (r % 2) * 0.008, 0.19 - r * 0.012,
                                                         -0.004), "PaintedMetal_VeryDark", coll, segs=6, frame=fr)
    box("HazardBase", (0.13, 0.014, 0.003), (0, 0.158, -0.0045), "PaintedMetal_Yellow", coll, 0, fr)
    for k in range(6):
        x0 = -0.058 + k * 0.02
        poly_prism(f"HazardStripe{k}", [(x0, 0.152), (x0 + 0.01, 0.152), (x0 + 0.017, 0.164), (x0 + 0.007, 0.164)],
                   -0.004, -0.001, "PaintedMetal_VeryDark", coll, fr)
    for sx in (-1, 1):
        box(f"KickSlot{sx}", (0.1, 0.018, 0.004), (sx * 0.075, -0.192, -0.004), "PaintedMetal_Darker", coll, 0.001,
            fr)
        box(f"KickLight{sx}", (0.09, 0.008, 0.002), (sx * 0.075, -0.192, -0.0015), "Emissive", coll, 0, fr)
        for k in range(2):
            box(f"SideLed{sx}_{k}", (0.008, 0.005, 0.002), (sx * 0.158, 0.06 - 0.01 * k, -0.004), "Emissive", coll,
                0, fr)

    # Terminal module in the bay
    mcy = cy - 0.005
    poly_prism("Module", octagon(0, mcy, 0.1, 0.11, 0.028), -0.07, -0.045, "PaintedMetal_Darker", coll, fr, 0.003)
    sy = cy + 0.025
    cylinder("ScreenBezel", 0.06, 0.008, (0, sy, -0.041), "PaintedMetal_Darker", coll, segs=32, bevel=0.002, frame=fr)
    ring("ScreenRing", 0.057, 0.05, 0.004, (0, sy, -0.036), "Emissive", coll, segs=32, frame=fr)
    cylinder("SmallScreenGlass_section_2", 0.05, 0.003, (0, sy, -0.0365), "PaintedMetalScratched_VeryDark", coll,
             segs=32, frame=fr)
    ring("UI_Ring", 0.033, 0.029, 0.002, (0, sy, -0.034), "Emissive", coll, segs=32, frame=fr)
    cylinder("UI_Dot", 0.009, 0.002, (0, sy, -0.034), "Emissive", coll, segs=12, frame=fr)
    for k in range(3):
        box(f"ModuleLed{k}", (0.008, 0.006, 0.002), (-0.078, sy + 0.02 - 0.014 * k, -0.044), "Emissive", coll, 0,
            fr)
        box(f"ModuleButton{k}", (0.009, 0.008, 0.004), (0.078, sy + 0.02 - 0.014 * k, -0.043), "Rubber", coll,
            0.001, fr)
    box("KeypadPlate", (0.07, 0.03, 0.004), (0.03, -0.09, -0.042), "BlackMetal", coll, 0.001, fr)
    for c in range(4):
        box(f"Key{c}", (0.013, 0.012, 0.004), (0.008 + c * 0.0155, -0.09, -0.041), "BlackMattePlastic", coll,
            0.0012, fr)
    box("WarnPlate", (0.04, 0.012, 0.003), (-0.045, -0.09, -0.0425), "PaintedMetal_Yellow", coll, 0.0005, fr)

    return fr @ Matrix.Translation((0, cy, -0.04)) @ Matrix.Diagonal((0.185, 0.205, 0.075, 1.0))


def build_small():
    """Full, airtight 0.5 m cube in the same style as the large block, with fewer, larger details."""
    scene, main, colc = new_scene("SEShipMcpSmall")
    h = HS
    a, c = h - 0.08, 0.03

    # Core: kept inside the chamfered pillars (x + y < 2h - c) and recessed at the front for the bay
    box("Core", (0.46, 0.41, 0.46), (0, 0.025, 0), "PaintedMetal_VeryDark", main)

    corner = [(a, a), (h, a), (h, h - c), (h - c, h), (a, h)]
    for sx in (-1, 1):
        for sy in (-1, 1):
            pts = [(sx * x, sy * y) for x, y in corner]
            tag = f"{'R' if sx > 0 else 'L'}{'B' if sy > 0 else 'F'}"
            poly_prism(f"Pillar{tag}", pts, -h + 0.045, h - 0.045, "PaintedMetal_Colorable", main, bevel=0.004)
            for z0, z1 in ((h - 0.045, h), (-h, -h + 0.045)):
                poly_prism(f"Cap{tag}{'Top' if z0 > 0 else 'Bot'}", pts, z0, z1, "PaintedMetal_Darker", main,
                           bevel=0.008)

    L = 2 * a
    for sz in (-1, 1):
        for s in (-1, 1):
            box(f"RailX{s}{sz}", (L, 0.045, 0.045), (0, s * (h - 0.0225), sz * (h - 0.0225)),
                "PaintedMetal_Colorable", main, bevel=0.009, segments=2)
            box(f"RailY{s}{sz}", (0.045, L, 0.045), (s * (h - 0.0225), 0, sz * (h - 0.0225)),
                "PaintedMetal_Colorable", main, bevel=0.009, segments=2)

    small_side("Right", face_frame((0, 1, 0), (0, 0, 1), (1, 0, 0), h), main)
    small_side("Left", face_frame((0, -1, 0), (0, 0, 1), (-1, 0, 0), h), main)
    small_side("Back", face_frame((-1, 0, 0), (0, 0, 1), (0, 1, 0), h), main)
    small_cap("Top", face_frame((1, 0, 0), (0, 1, 0), (0, 0, 1), h), main)
    small_cap("Bottom", face_frame((1, 0, 0), (0, -1, 0), (0, 0, -1), h), main)
    term = small_front(face_frame((1, 0, 0), (0, 0, 1), (0, -1, 0), h), main)

    box("Col_Cube", (0.5, 0.5, 0.5), (0, 0, 0), "BlackMetal", colc)

    # Object names are unique per .blend file; any "detector_terminal_<n>" opens the terminal.
    add_empty("dummy_detector_terminal_2", main, term, highlight="SmallScreenGlass_section_2")
    return scene


# --------------------------------------------------------------------------------------
# Build, save, export, render
# --------------------------------------------------------------------------------------
def export_fbx(scene, path):
    main = next(c for c in scene.collection.children if c.name.startswith("Main"))
    bpy.ops.export_scene.fbx(
        filepath=path, collection=main.name, object_types={"MESH", "EMPTY"},
        apply_scale_options="FBX_SCALE_ALL", axis_forward="-Z", axis_up="Y",
        mesh_smooth_type="FACE", use_mesh_modifiers=True, add_leaf_bones=False,
    )


def render(scene, path, cell):
    engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.render.resolution_x = 1400
    scene.render.resolution_y = 1050
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    world = bpy.data.worlds.new(f"World_{scene.name}")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.012, 0.014, 0.02, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
    scene.world = world

    tmp = bpy.data.collections.new(f"Preview ({scene.name})")
    scene.collection.children.link(tmp)
    colc = next(c for c in scene.collection.children if c.name.startswith("Collision"))
    colc.hide_render = True

    def light(name, kind, energy, loc, size=1.0, color=(1, 1, 1)):
        ld = bpy.data.lights.new(name, kind)
        ld.energy = energy
        ld.color = color
        if kind == "AREA":
            ld.size = size
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        lo.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        tmp.objects.link(lo)

    s = cell / 2.5
    light("Key", "AREA", 900 * s * s, (-3.5 * s, -4.5 * s, 4.5 * s), size=3 * s)
    light("Fill", "AREA", 250 * s * s, (4.5 * s, -2.5 * s, 2.0 * s), size=3 * s, color=(0.75, 0.85, 1.0))
    light("Rim", "AREA", 600 * s * s, (1.5 * s, 5.0 * s, 4.0 * s), size=2 * s)

    # Floor/wall context
    box("PreviewFloor", (30 * s, 30 * s, 0.02 * s), (0, 0, -cell / 2 - 0.011 * s), "PaintedMetal_VeryDark", tmp)

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 50
    cam = bpy.data.objects.new("Cam", cam_d)
    tmp.objects.link(cam)
    scene.camera = cam
    views = {"front3q": Vector((-1.0, -1.6, 0.55)), "front": Vector((0.0, -1.0, 0.12)),
             "back3q": Vector((1.3, 1.4, 0.9))}
    target = Vector((0, 0, 0))
    outs = []
    for vname, dirv in views.items():
        dist = 8.0 * s
        cam.location = target + dirv.normalized() * dist
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = f"{path}_{vname}.png"
        bpy.ops.render.render(write_still=True, scene=scene.name)
        outs.append(scene.render.filepath)

    colc.hide_render = False
    return outs


def merge_main(scene):
    """SEUT exports a Main collection only if it has a single top-level object, as in Keen's own FBX files.
    Merge all meshes into one root object (one material slot per vanilla material) and parent the
    highlight targets (screen glass) and the dummies to it."""
    main = next(c for c in scene.collection.children if c.name.startswith("Main"))
    keep = {o.get("highlight") for o in main.objects if o.type == "EMPTY"}
    parts = [o for o in main.objects if o.type == "MESH" and o.name not in keep]
    mats, bm = [], bmesh.new()
    for o in parts:
        start = len(bm.faces)
        bm.from_mesh(o.data)
        bm.faces.ensure_lookup_table()
        mat = o.data.materials[0]
        if mat not in mats:
            mats.append(mat)
        for f in bm.faces[start:]:
            f.material_index = mats.index(mat)
    box_uv(bm)  # bmesh.from_mesh keeps only the first part's UVs; project them again on the merged mesh
    me = bpy.data.meshes.new(f"{scene.name}_Model")
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    for o in parts:
        old = o.data
        bpy.data.objects.remove(o)
        if old.users == 0:
            bpy.data.meshes.remove(old)
    root = bpy.data.objects.new(f"{scene.name}_Model", me)
    main.objects.link(root)
    for o in list(main.objects):
        if o is not root:
            o.parent = root
    return root


def main():
    # Start from an empty file
    default_scene = bpy.context.scene
    for sc in list(bpy.data.scenes):
        if sc != default_scene:
            bpy.data.scenes.remove(sc)
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)

    large = build_large(default_scene)
    small = build_small()

    for scene in (large, small):
        if MERGE:
            merge_main(scene)
        for c in scene.collection.children:
            if c.name.startswith("Collision"):
                for o in c.objects:
                    o.display_type = "WIRE"

    bpy.context.preferences.filepaths.save_version = 0
    blend = os.path.join(OUT_DIR, "ShipCompanionInterface.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
    export_fbx(large, os.path.join(OUT_DIR, "SEShipMcpLarge.fbx"))
    export_fbx(small, os.path.join(OUT_DIR, "SEShipMcpSmall.fbx"))
    print("SAVED", blend)

    if RENDER:
        rdir = os.path.join(OUT_DIR, "renders")
        os.makedirs(rdir, exist_ok=True)
        render(large, os.path.join(rdir, "SEShipMcpLarge"), 2.5)
        render(small, os.path.join(rdir, "SEShipMcpSmall"), 0.5)
        # Preview lights, camera and floor exist only in memory; the saved .blend stays clean.
    for scene in (large, small):
        tris = sum(len(o.data.polygons) for o in scene.objects if o.type == "MESH"
                   and o.users_collection[0].name.startswith("Main"))
        print(f"STATS {scene.name}: {tris} faces")


main()
