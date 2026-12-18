"""Find z-fighting and inside-out parts in the block models.

Z-fighting: overlapping faces that lie in the same plane and face the same way. Inside out: a closed part whose
faces point inwards (negative enclosed volume); Space Engineers draws only front faces, so such a part renders
wrongly. Run on a build made with --no-merge so every part can be checked on its own.

    blender --background assets/ShipCompanionInterface/ShipCompanionInterface.blend \
        --python tools/blender/check_zfighting.py [-- --max=40]

Every mesh in the Main collections is checked (after the build script merges the parts, that is one root mesh
per block, plus the highlight target). Two faces z-fight when their planes coincide within PLANE_EPS, their
normals point the same way and their polygons overlap by more than AREA_EPS. Exits with code 1 when any pair is found.
"""
import math
import sys
from collections import defaultdict

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

PLANE_EPS = 0.0005   # metres: closer than this the depth buffer cannot separate two surfaces reliably
AREA_EPS = 1e-6      # square metres
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MAX_REPORT = next((int(a.split("=", 1)[1]) for a in argv if a.startswith("--max=")), 40)


def plane_basis(normal):
    helper = Vector((0, 0, 1)) if abs(normal.z) < 0.9 else Vector((1, 0, 0))
    u = normal.cross(helper).normalized()
    return u, normal.cross(u).normalized()


def clip(subject, edge_a, edge_b):
    """Sutherland-Hodgman: keep the part of a polygon left of the edge a->b (2D tuples)."""
    def inside(p):
        return (edge_b[0] - edge_a[0]) * (p[1] - edge_a[1]) - (edge_b[1] - edge_a[1]) * (p[0] - edge_a[0]) >= -1e-12

    def cross_point(p, q):
        x1, y1, x2, y2 = edge_a[0], edge_a[1], edge_b[0], edge_b[1]
        x3, y3, x4, y4 = p[0], p[1], q[0], q[1]
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-15:
            return q
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))

    output = []
    for i, current in enumerate(subject):
        previous = subject[i - 1]
        if inside(current):
            if not inside(previous):
                output.append(cross_point(previous, current))
            output.append(current)
        elif inside(previous):
            output.append(cross_point(previous, current))
    return output


def area(poly):
    return 0.5 * sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly)))


def ccw(poly):
    return poly if area(poly) >= 0 else list(reversed(poly))


def overlap(a, b):
    """The overlapping polygon of two convex polygons (2D), or an empty list."""
    result = ccw(a)
    edges = ccw(b)
    for i in range(len(edges)):
        if not result:
            return []
        result = clip(result, edges[i - 1], edges[i])
    return result if len(result) >= 3 else []


def triangles(face_points):
    return [[face_points[0], face_points[i], face_points[i + 1]] for i in range(1, len(face_points) - 1)]


def solids(scene):
    trees = []
    for obj in scene.objects:
        if obj.type == "MESH" and any(c.name.startswith("Main") for c in obj.users_collection):
            mesh = obj.data
            vertices = [obj.matrix_world @ v.co for v in mesh.vertices]
            trees.append((obj.name, BVHTree.FromPolygons(vertices, [p.vertices for p in mesh.polygons])))
    return trees


def inside(point, tree):
    """Ray parity test: an odd number of crossings means the point is inside the closed part."""
    direction = Vector((0.5773, 0.5779, 0.5767)).normalized()
    crossings, origin = 0, point.copy()
    for _ in range(64):
        hit = tree.ray_cast(origin, direction)
        if hit[0] is None:
            break
        crossings += 1
        origin = hit[0] + direction * 1e-5
    return crossings % 2 == 1


def hidden(point, names, trees):
    return any(name not in names and inside(point, tree) for name, tree in trees)


def check_scene(scene):
    trees = solids(scene)
    faces = []
    for obj in scene.objects:
        if obj.type != "MESH" or not any(c.name.startswith("Main") for c in obj.users_collection):
            continue
        matrix = obj.matrix_world
        mesh = obj.data
        for poly in mesh.polygons:
            if poly.area < AREA_EPS:
                continue
            normal = (matrix.to_3x3() @ poly.normal).normalized()
            points = [matrix @ mesh.vertices[v].co for v in poly.vertices]
            material = mesh.materials[poly.material_index].name if mesh.materials else ""
            faces.append((obj.name, poly.index, normal, points, material))

    groups = defaultdict(list)
    for face in faces:
        normal, points = face[2], face[3]
        key = (round(normal.x, 3), round(normal.y, 3), round(normal.z, 3))
        groups[key].append(face)

    found = []
    for key, members in groups.items():
        normal = Vector(key).normalized()
        u, v = plane_basis(normal)
        projected = []
        for face in members:
            distance = normal.dot(face[3][0])
            flat = [(u.dot(p), v.dot(p)) for p in face[3]]
            xs, ys = [p[0] for p in flat], [p[1] for p in flat]
            projected.append((distance, (min(xs), min(ys), max(xs), max(ys)), flat, face))
        projected.sort(key=lambda item: item[0])
        for i, (d1, box1, flat1, face1) in enumerate(projected):
            for d2, box2, flat2, face2 in projected[i + 1:]:
                if d2 - d1 > PLANE_EPS:
                    break
                if box1[2] <= box2[0] or box2[2] <= box1[0] or box1[3] <= box2[1] or box2[3] <= box1[1]:
                    continue
                pieces = [piece for t1 in triangles(flat1) for t2 in triangles(flat2) if (piece := overlap(t1, t2))]
                shared = sum(abs(area(piece)) for piece in pieces)
                if shared > AREA_EPS:
                    centre = sum(face1[3], Vector()) / len(face1[3])
                    offset = (d1 + d2) / 2 + 0.0008
                    probes = [u * (sum(p[0] for p in piece) / len(piece)) + v * (sum(p[1] for p in piece) / len(piece))
                              + normal * offset for piece in pieces if abs(area(piece)) > AREA_EPS / 10]
                    if face1[0] != face2[0] and probes and all(
                            hidden(probe, {face1[0], face2[0]}, trees) for probe in probes):
                        continue  # buried inside another part everywhere: never rendered
                    found.append((shared, f"{face1[0]}:{face1[4]}", f"{face2[0]}:{face2[4]}", centre, normal))
    return found


def inverted_parts(scene):
    names = []
    for obj in scene.objects:
        if obj.type != "MESH" or not any(c.name.startswith("Main") for c in obj.users_collection):
            continue
        mesh = obj.data
        volume = 0.0
        for poly in mesh.polygons:
            v = [obj.matrix_world @ mesh.vertices[i].co for i in poly.vertices]
            for i in range(1, len(v) - 1):
                volume += v[0].dot(v[i].cross(v[i + 1])) / 6
        if volume < 0:
            names.append(obj.name)
    return names


total = 0
for scene in bpy.data.scenes:
    if not scene.name.startswith("SEShipMcp"):
        continue
    inverted = inverted_parts(scene)
    total += len(inverted)
    print(f"[zfight] {scene.name}: {len(inverted)} inside-out part(s) {inverted[:20]}")
    found = check_scene(scene)
    total += len(found)
    print(f"[zfight] {scene.name}: {len(found)} overlapping coplanar face pair(s)")
    for shared, mat1, mat2, centre, normal in sorted(found, key=lambda f: -f[0])[:MAX_REPORT]:
        print(f"[zfight]   {shared * 1e4:8.1f} cm2  {mat1:40s} / {mat2:40s} at "
              f"({centre.x:+.3f}, {centre.y:+.3f}, {centre.z:+.3f}) normal "
              f"({normal.x:+.2f}, {normal.y:+.2f}, {normal.z:+.2f})")
sys.exit(1 if total else 0)
