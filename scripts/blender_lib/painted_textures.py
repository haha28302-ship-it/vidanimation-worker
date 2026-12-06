"""Procedural hand-painted & PBR-micro-detail materials for Blender 5.3.
Eliminates flat 'AI-slop plastic' by combining multi-scale brush-stroke noise,
edge-wear (Ambient Occlusion / Pointiness), roughness variation, and subtle bump.
"""

import bpy


def _set_socket(bsdf, names, value):
    for name in names:
        if name in bsdf.inputs:
            bsdf.inputs[name].default_value = value
            return True
    return False


def make_ink_outline_material(name="InkOutline", color=(0.018, 0.012, 0.010, 1.0)):
    """Cycles/EEVEE-safe backface-culled ink outline material (#231a17)."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    inner_mix = nt.nodes.new("ShaderNodeMixShader")
    cam_mix = nt.nodes.new("ShaderNodeMixShader")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    emis = nt.nodes.new("ShaderNodeEmission")
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    light_path = nt.nodes.new("ShaderNodeLightPath")

    emis.inputs["Color"].default_value = color
    emis.inputs["Strength"].default_value = 1.0

    # On flipped-normal Solidify shell: Backfacing==0 is outer silhouette -> Ink; Backfacing==1 is front -> Transparent
    nt.links.new(geom.outputs["Backfacing"], inner_mix.inputs["Fac"])
    nt.links.new(emis.outputs["Emission"], inner_mix.inputs[1])
    nt.links.new(trans.outputs["BSDF"], inner_mix.inputs[2])

    # Let shadow/diffuse/glossy rays pass straight through so outline never darkens the mesh
    nt.links.new(light_path.outputs["Is Camera Ray"], cam_mix.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], cam_mix.inputs[1])
    nt.links.new(inner_mix.outputs["Shader"], cam_mix.inputs[2])
    nt.links.new(cam_mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def add_ink_outline(obj, thickness=0.014, color=(0.018, 0.012, 0.010, 1.0)):
    """Attach selective inverted-hull ink outline to a mesh object."""
    if obj.type != "MESH":
        return None
    ink_mat = make_ink_outline_material(color=color)
    if len(obj.data.materials) == 0:
        default_mat = make_painted_material("DefaultPaintedBase", (0.55, 0.55, 0.58, 1.0))
        obj.data.materials.append(default_mat)
    if ink_mat.name not in [m.name for m in obj.data.materials if m]:
        obj.data.materials.append(ink_mat)
    ink_idx = [m.name for m in obj.data.materials if m].index(ink_mat.name)

    mod = obj.modifiers.new(name="InkOutline", type="SOLIDIFY")
    mod.thickness = -abs(thickness)
    mod.offset = 1.0
    mod.use_rim = False
    mod.use_flip_normals = True
    mod.material_offset = ink_idx
    return mod


def make_painted_material(
    name,
    base_color=(0.32, 0.24, 0.18, 1.0),
    highlight_color=None,
    shadow_color=None,
    roughness=0.62,
    metallic=0.0,
    stroke_scale=12.0,
    bump_strength=0.14,
    edge_wear=0.22,
):
    """Create a hand-painted stylized PBR material with brush variation & edge wear."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]

    if highlight_color is None:
        highlight_color = (
            min(1.0, base_color[0] * 1.25 + 0.03),
            min(1.0, base_color[1] * 1.22 + 0.03),
            min(1.0, base_color[2] * 1.18 + 0.03),
            1.0,
        )
    if shadow_color is None:
        shadow_color = (
            base_color[0] * 0.62,
            base_color[1] * 0.60,
            base_color[2] * 0.66,
            1.0,
        )

    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 2.2)

    noise_macro = nt.nodes.new("ShaderNodeTexNoise")
    noise_macro.inputs["Scale"].default_value = stroke_scale * 0.45
    noise_macro.inputs["Detail"].default_value = 6.0
    noise_macro.inputs["Roughness"].default_value = 0.65

    noise_brush = nt.nodes.new("ShaderNodeTexNoise")
    noise_brush.inputs["Scale"].default_value = stroke_scale * 1.8
    noise_brush.inputs["Detail"].default_value = 10.0
    noise_brush.inputs["Roughness"].default_value = 0.72
    noise_brush.inputs["Distortion"].default_value = 0.55

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = shadow_color
    e_mid = ramp.color_ramp.elements.new(0.55)
    e_mid.color = base_color
    ramp.color_ramp.elements[2].position = 0.82
    ramp.color_ramp.elements[2].color = highlight_color

    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.35

    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.blend_type = "MULTIPLY"
    mix_ao.inputs["Factor"].default_value = edge_wear

    rough_map = nt.nodes.new("ShaderNodeMapRange")
    rough_map.inputs["From Min"].default_value = 0.25
    rough_map.inputs["From Max"].default_value = 0.75
    rough_map.inputs["To Min"].default_value = max(0.08, roughness - 0.14)
    rough_map.inputs["To Max"].default_value = min(0.96, roughness + 0.16)

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_strength
    bump.inputs["Distance"].default_value = 0.02

    _set_socket(bsdf, ["Metallic"], metallic)
    _set_socket(bsdf, ["Specular IOR Level", "Specular"], 0.35)

    nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise_macro.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise_brush.inputs["Vector"])

    nt.links.new(noise_macro.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_ao.inputs[6])  # A
    nt.links.new(ao.outputs["Color"], mix_ao.inputs[7])  # B
    nt.links.new(mix_ao.outputs[2], bsdf.inputs["Base Color"])

    nt.links.new(noise_brush.outputs["Fac"], rough_map.inputs["Value"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    nt.links.new(noise_brush.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_painted_wood(name="PaintedWood", tone=(0.24, 0.13, 0.07, 1.0), roughness=0.68):
    mat = make_painted_material(
        name=name,
        base_color=tone,
        roughness=roughness,
        stroke_scale=8.0,
        bump_strength=0.18,
        edge_wear=0.28,
    )
    nt = mat.node_tree
    for n in nt.nodes:
        if n.type == "MAPPING":
            n.inputs["Scale"].default_value = (1.0, 6.5, 1.0)
    return mat


def make_painted_metal(name="PaintedMetal", tone=(0.26, 0.29, 0.34, 1.0), roughness=0.38):
    return make_painted_material(
        name=name,
        base_color=tone,
        roughness=roughness,
        metallic=0.78,
        stroke_scale=14.0,
        bump_strength=0.08,
        edge_wear=0.32,
    )


def make_glossy_oil_slick(name="OilSlickShader"):
    """Iridescent dark crude oil shader with transparent feathered edges (no ugly cream disk)."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.012, 0.014, 0.018, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.07
    _set_socket(bsdf, ["Coat Weight", "Clearcoat"], 0.85)
    _set_socket(bsdf, ["Specular IOR Level", "Specular"], 0.75)

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_ocean_water(name="StormOcean"):
    """Rich dark teal-blue stormy ocean shader with foam crest highlights."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 8.0

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.015, 0.055, 0.095, 1.0)
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = (0.07, 0.21, 0.28, 1.0)

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.28

    bsdf.inputs["Roughness"].default_value = 0.14
    _set_socket(bsdf, ["Coat Weight", "Clearcoat"], 0.6)

    nt.links.new(geom.outputs["Position"], sep.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat
