"""Articulated Bezier rubber-hose Stickman rig for Blender 5.3.
Replaces flat cutout planes with true 3D curved limbs, expressive face swaps,
volume-preserving squash & stretch, and subtle breathing.
"""

import math
import bpy
from . import painted_textures


def _make_emission_mat(name, color):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emis = nt.nodes.new("ShaderNodeEmission")
    emis.inputs["Color"].default_value = color
    emis.inputs["Strength"].default_value = 1.0
    nt.links.new(emis.outputs["Emission"], out.inputs["Surface"])
    return mat


def _make_bezier_limb(name, points, bevel_depth=0.045, mat=None, parent=None):
    curve = bpy.data.curves.new(name=name + "_Curve", type="CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 12
    curve.bevel_depth = bevel_depth
    curve.bevel_resolution = 4
    curve.use_fill_caps = True

    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for i, pt in enumerate(points):
        bp = spline.bezier_points[i]
        bp.co = pt
        bp.handle_left_type = "AUTO"
        bp.handle_right_type = "AUTO"

    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    if mat:
        obj.data.materials.append(mat)
    if parent:
        obj.parent = parent
    return obj


def _set_curve_points(obj, pts):
    spline = obj.data.splines[0]
    for i, pt in enumerate(pts):
        spline.bezier_points[i].co = pt


def create_stickman(
    name="Stickman",
    location=(0.0, 0.0, 0.0),
    scale=1.0,
    limb_color=(0.04, 0.04, 0.05, 1.0),
    head_color=(0.96, 0.95, 0.92, 1.0),
    accent_color=(0.92, 0.25, 0.18, 1.0),
):
    """Build an articulated 3D stickman with Bezier limbs & swappable expressions."""
    root = bpy.data.objects.new(name + "_Root", None)
    root.empty_display_type = "PLAIN_AXES"
    root.location = location
    root.scale = (scale, scale, scale)
    bpy.context.collection.objects.link(root)

    limb_mat = painted_textures.make_painted_material(
        name + "_LimbMat", base_color=limb_color, roughness=0.45, bump_strength=0.04, edge_wear=0.12
    )
    head_mat = painted_textures.make_painted_material(
        name + "_HeadMat", base_color=head_color, roughness=0.35, bump_strength=0.04, edge_wear=0.08
    )
    try:
        bsdf = next(n for n in head_mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Emission Color"].default_value = head_color
        bsdf.inputs["Emission Strength"].default_value = 0.08
    except Exception:
        pass
    eye_mat = _make_emission_mat(name + "_EyeInk", (0.02, 0.02, 0.03, 1.0))
    hat_mat = painted_textures.make_painted_material(
        name + "_AccentMat", base_color=accent_color, roughness=0.52, edge_wear=0.22
    )

    # Hip / Torso pivot for squash & stretch
    body = bpy.data.objects.new(name + "_Body", None)
    body.parent = root
    bpy.context.collection.objects.link(body)

    # Torso & Limbs (Bezier tubes)
    torso = _make_bezier_limb(name + "_Torso", [(0, 0, 0.72), (0, 0, 1.05), (0, 0, 1.38)], 0.055, limb_mat, body)
    leg_l = _make_bezier_limb(name + "_LegL", [(-0.10, 0, 0.74), (-0.15, -0.05, 0.38), (-0.14, 0.0, 0.04)], 0.045, limb_mat, body)
    leg_r = _make_bezier_limb(name + "_LegR", [(0.10, 0, 0.74), (0.15, 0.05, 0.38), (0.14, 0.0, 0.04)], 0.045, limb_mat, body)
    arm_l = _make_bezier_limb(name + "_ArmL", [(-0.08, 0, 1.30), (-0.32, -0.06, 1.08), (-0.42, -0.14, 0.85)], 0.040, limb_mat, body)
    arm_r = _make_bezier_limb(name + "_ArmR", [(0.08, 0, 1.30), (0.32, -0.06, 1.08), (0.42, -0.14, 0.85)], 0.040, limb_mat, body)

    # Head sphere with selective ink outline
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.23, location=(0, 0, 1.63))
    head = bpy.context.active_object
    bpy.ops.object.shade_smooth()
    head.name = name + "_Head"
    head.parent = body
    head.data.materials.append(head_mat)
    painted_textures.add_ink_outline(head, thickness=0.015)

    # Eyes, Brows + Mouth (parented to Head, facing -Y)
    eyes = {}
    brows = {}
    for side, sx in [("L", -0.075), ("R", 0.075)]:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.032, location=(sx, -0.205, 0.035))
        e = bpy.context.active_object
        bpy.ops.object.shade_smooth()
        e.name = f"{name}_Eye{side}"
        e.scale = (0.85, 0.45, 1.25)
        e.parent = head
        e.data.materials.append(eye_mat)
        eyes[side] = e

        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sx, -0.215, 0.088))
        br = bpy.context.active_object
        br.name = f"{name}_Brow{side}"
        br.scale = (0.065, 0.02, 0.014)
        br.rotation_euler = (0.0, 0.18 if side == "L" else -0.18, 0.0)
        br.parent = head
        br.data.materials.append(eye_mat)
        brows[side] = br

    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.038, depth=0.02, location=(0.0, -0.21, -0.075), rotation=(math.pi / 2, 0, 0))
    mouth = bpy.context.active_object
    bpy.ops.object.shade_smooth()
    mouth.name = name + "_Mouth"
    mouth.scale = (1.3, 0.4, 0.5)
    mouth.parent = head
    mouth.data.materials.append(eye_mat)

    # Optional Raincoat / Sailor Cap accent
    bpy.ops.mesh.primitive_cone_add(vertices=16, radius1=0.26, radius2=0.14, depth=0.14, location=(0.0, 0.0, 0.21))
    hat = bpy.context.active_object
    bpy.ops.object.shade_smooth()
    hat.name = name + "_Hat"
    hat.parent = head
    hat.data.materials.append(hat_mat)
    painted_textures.add_ink_outline(hat, thickness=0.011)

    return {
        "root": root,
        "body": body,
        "head": head,
        "hat": hat,
        "eyes": eyes,
        "brows": brows,
        "mouth": mouth,
        "torso": torso,
        "leg_l": leg_l,
        "leg_r": leg_r,
        "arm_l": arm_l,
        "arm_r": arm_r,
    }


def apply_squash_stretch(rig, frame, s_z):
    """Volume-preserving squash & stretch on body pivot."""
    s_xy = 1.0 / math.sqrt(max(0.45, s_z))
    rig["body"].scale = (s_xy, s_xy, s_z)
    rig["body"].keyframe_insert(data_path="scale", frame=frame)


def set_expression(rig, frame, mood="neutral"):
    """Instant (CONSTANT) face expression swap."""
    eye_l = rig["eyes"]["L"]
    eye_r = rig["eyes"]["R"]
    mouth = rig["mouth"]

    if mood == "shock":
        eye_scale = (1.15, 0.45, 1.65)
        mouth_scale = (1.15, 0.5, 1.65)
    elif mood == "strain":
        eye_scale = (1.1, 0.45, 0.35)
        mouth_scale = (1.6, 0.5, 0.45)
    elif mood == "blink":
        eye_scale = (1.0, 0.45, 0.12)
        mouth_scale = (1.2, 0.4, 0.45)
    elif mood == "talk":
        eye_scale = (0.90, 0.45, 1.30)
        mouth_scale = (1.35, 0.45, 1.15)
    else:
        eye_scale = (0.85, 0.45, 1.25)
        mouth_scale = (1.30, 0.40, 0.50)

    for obj, sc in [(eye_l, eye_scale), (eye_r, eye_scale), (mouth, mouth_scale)]:
        obj.scale = sc
        obj.keyframe_insert(data_path="scale", frame=frame)
        if obj.animation_data and obj.animation_data.action:
            act = obj.animation_data.action
            fcurves = getattr(act, "fcurves", None)
            if fcurves is None and hasattr(act, "layers"):
                fcurves = []
                for layer in act.layers:
                    for strip in getattr(layer, "strips", []):
                        for bag in getattr(strip, "channelbags", []):
                            fcurves.extend(getattr(bag, "fcurves", []))
            for fcu in (fcurves or []):
                for kp in fcu.keyframe_points:
                    if int(round(kp.co.x)) == frame:
                        kp.interpolation = "CONSTANT"


def animate_panic_action(rig, start_frame, end_frame, fps=30, step=4, phase=0.0):
    """Animate expressive breathing, flailing Bezier arms, and periodic blinks/swaps."""
    for f in range(start_frame, end_frame + 1, step):
        t = (f - start_frame) / float(fps)
        wave = math.sin(t * 7.5 + phase)
        bob = math.sin(t * 5.0 + phase) * 0.035

        rig["body"].location = (0.0, 0.0, bob)
        rig["body"].keyframe_insert(data_path="location", frame=f)

        rig["head"].rotation_euler = (
            0.12 * math.sin(t * 4.5 + phase),
            0.08 * math.cos(t * 3.8 + phase),
            0.18 * math.sin(t * 3.1 + phase),
        )
        rig["head"].keyframe_insert(data_path="rotation_euler", frame=f)

        # Animate arm Bezier shapes via shape/bend rotation or direct curve point updates
        _set_curve_points(
            rig["arm_l"],
            [(-0.08, 0, 1.30), (-0.34, -0.08, 1.28 + 0.18 * wave), (-0.48, -0.18, 1.48 + 0.25 * wave)],
        )
        _set_curve_points(
            rig["arm_r"],
            [(0.08, 0, 1.30), (0.34, -0.08, 1.28 - 0.18 * wave), (0.48, -0.18, 1.48 - 0.25 * wave)],
        )
        for arm in (rig["arm_l"], rig["arm_r"]):
            for bp in arm.data.splines[0].bezier_points:
                bp.keyframe_insert(data_path="co", frame=f)

        if f % (fps * 2) < step:
            set_expression(rig, f, "shock")
        elif f % (fps * 2) == step * 4:
            set_expression(rig, f, "strain")
        elif f % int(fps * 1.4) < step:
            set_expression(rig, f, "blink")
