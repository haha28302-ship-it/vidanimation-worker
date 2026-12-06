"""6-part hinged R6 Blocky Character rig for blocky-story & pixel-machine styles."""

import math
import bpy
from . import painted_textures


def _bevel_box(name, size, loc, mat, parent=None, outline=True):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

    bev = obj.modifiers.new(name="Bevel", type="BEVEL")
    bev.width = 0.025
    bev.segments = 2

    obj.data.materials.append(mat)
    if outline:
        painted_textures.add_ink_outline(obj, thickness=0.013)
    if parent:
        obj.parent = parent
    return obj


def create_blocky_character(
    name="BlockyChar",
    location=(0.0, 0.0, 0.0),
    rotation_z=0.0,
    shirt_color=(0.14, 0.45, 0.88, 1.0),
    pants_color=(0.16, 0.20, 0.28, 1.0),
    skin_color=(0.96, 0.78, 0.56, 1.0),
):
    """Build a 6-part hinged R6 blocky character with crisp bevels and face."""
    root = bpy.data.objects.new(name + "_Root", None)
    root.location = location
    root.rotation_euler = (0.0, 0.0, rotation_z)
    bpy.context.collection.objects.link(root)

    shirt_mat = painted_textures.make_painted_material(name + "_Shirt", shirt_color, roughness=0.55)
    pants_mat = painted_textures.make_painted_material(name + "_Pants", pants_color, roughness=0.65)
    skin_mat = painted_textures.make_painted_material(name + "_Skin", skin_color, roughness=0.45)
    ink_mat = painted_textures.make_painted_material(name + "_FaceInk", (0.03, 0.03, 0.04, 1.0), roughness=0.3)

    # Legs pivot at hip (z=0.72)
    leg_l_piv = bpy.data.objects.new(name + "_LegLPiv", None)
    leg_l_piv.location = (-0.18, 0.0, 0.72)
    leg_l_piv.parent = root
    bpy.context.collection.objects.link(leg_l_piv)
    _bevel_box(name + "_LegL", (0.32, 0.34, 0.72), (0.0, 0.0, -0.36), pants_mat, leg_l_piv)

    leg_r_piv = bpy.data.objects.new(name + "_LegRPiv", None)
    leg_r_piv.location = (0.18, 0.0, 0.72)
    leg_r_piv.parent = root
    bpy.context.collection.objects.link(leg_r_piv)
    _bevel_box(name + "_LegR", (0.32, 0.34, 0.72), (0.0, 0.0, -0.36), pants_mat, leg_r_piv)

    # Torso
    torso = _bevel_box(name + "_Torso", (0.68, 0.36, 0.74), (0.0, 0.0, 1.09), shirt_mat, root)

    # Arms pivot at shoulder (z=1.38)
    arm_l_piv = bpy.data.objects.new(name + "_ArmLPiv", None)
    arm_l_piv.location = (-0.52, 0.0, 1.38)
    arm_l_piv.parent = root
    bpy.context.collection.objects.link(arm_l_piv)
    _bevel_box(name + "_ArmL", (0.30, 0.32, 0.70), (0.0, 0.0, -0.28), shirt_mat, arm_l_piv)

    arm_r_piv = bpy.data.objects.new(name + "_ArmRPiv", None)
    arm_r_piv.location = (0.52, 0.0, 1.38)
    arm_r_piv.parent = root
    bpy.context.collection.objects.link(arm_r_piv)
    _bevel_box(name + "_ArmR", (0.30, 0.32, 0.70), (0.0, 0.0, -0.28), shirt_mat, arm_r_piv)

    # Head (beveled cylinder-like R6 block)
    head_piv = bpy.data.objects.new(name + "_HeadPiv", None)
    head_piv.location = (0.0, 0.0, 1.46)
    head_piv.parent = root
    bpy.context.collection.objects.link(head_piv)
    _bevel_box(name + "_Head", (0.54, 0.54, 0.52), (0.0, 0.0, 0.26), skin_mat, head_piv)

    # Eyes & smile facing -Y
    for side, sx in [("L", -0.10), ("R", 0.10)]:
        _bevel_box(f"{name}_Eye{side}", (0.07, 0.04, 0.11), (sx, -0.27, 0.30), ink_mat, head_piv, outline=False)
    _bevel_box(name + "_Mouth", (0.18, 0.04, 0.05), (0.0, -0.27, 0.15), ink_mat, head_piv, outline=False)

    return {
        "root": root,
        "torso": torso,
        "head": head_piv,
        "arm_l": arm_l_piv,
        "arm_r": arm_r_piv,
        "leg_l": leg_l_piv,
        "leg_r": leg_r_piv,
    }


def animate_walk_cycle(rig, start_frame, end_frame, fps=30, step=3, speed=8.5, swing=0.65):
    """Snappy R6 walk/run cycle with head bob and arm counter-swing."""
    for f in range(start_frame, end_frame + 1, step):
        t = (f - start_frame) / float(fps)
        ang = math.sin(t * speed) * swing
        bob = abs(math.cos(t * speed)) * 0.05

        rig["leg_l"].rotation_euler = (ang, 0.0, 0.0)
        rig["leg_r"].rotation_euler = (-ang, 0.0, 0.0)
        rig["arm_l"].rotation_euler = (-ang * 0.85, 0.0, -0.08)
        rig["arm_r"].rotation_euler = (ang * 0.85, 0.0, 0.08)
        rig["head"].rotation_euler = (0.05 * math.sin(t * speed * 0.5), 0.0, 0.08 * math.cos(t * speed * 0.5))

        for part in (rig["leg_l"], rig["leg_r"], rig["arm_l"], rig["arm_r"], rig["head"]):
            part.keyframe_insert(data_path="rotation_euler", frame=f)

        rig["root"].location.z = bob
        rig["root"].keyframe_insert(data_path="location", frame=f, index=2)
