"""World-space bounding-box QA & ground-contact helpers to prevent AI-slop clipping."""

import bpy
from mathutils import Vector


def world_aabb(obj):
    """Return (min_vec, max_vec) in world space for a mesh object."""
    bpy.context.view_layer.update()
    pts = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return Vector((min(xs), min(ys), min(zs))), Vector((max(xs), max(ys), max(zs)))


def snap_to_ground(obj, ground_z=0.0):
    """Shift object Z so its lowest bounding-box point rests cleanly on ground_z."""
    mn, _ = world_aabb(obj)
    obj.location.z += (ground_z - mn.z)
    bpy.context.view_layer.update()


def aabb_overlap(obj_a, obj_b, margin=0.0):
    """Return True if two mesh objects' world AABBs overlap beyond margin."""
    a_min, a_max = world_aabb(obj_a)
    b_min, b_max = world_aabb(obj_b)
    return (
        a_min.x < b_max.x - margin and a_max.x > b_min.x + margin
        and a_min.y < b_max.y - margin and a_max.y > b_min.y + margin
        and a_min.z < b_max.z - margin and a_max.z > b_min.z + margin
    )


def assert_no_clipping(pairs, margin=0.01):
    """Raise ValueError if any critical (obj_a, obj_b) pair clips."""
    for a, b in pairs:
        if aabb_overlap(a, b, margin=margin):
            raise ValueError(f"Clipping detected between {a.name} and {b.name}")
