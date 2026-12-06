"""Lighting, Sky Gradient, Volumetric Mist, Color Management & Compositor setup."""

import math
import bpy


def configure_render(scene, width, height, fps=30, samples=28, engine="CYCLES"):
    scene.render.engine = engine
    scene.render.resolution_x = int(width)
    scene.render.resolution_y = int(height)
    scene.render.resolution_percentage = 100
    scene.render.fps = int(fps)
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    if engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = int(samples)
        scene.cycles.use_denoising = True
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
        except Exception:
            pass
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.035
        scene.cycles.max_bounces = 4
        scene.cycles.diffuse_bounces = 2
        scene.cycles.glossy_bounces = 2
        scene.cycles.transmission_bounces = 2
        scene.cycles.transparent_max_bounces = 6
        try:
            scene.render.use_persistent_data = True
        except Exception:
            pass

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.view_transform = "Filmic"
            scene.view_settings.look = "Medium High Contrast"
        except Exception:
            pass
    scene.view_settings.exposure = 0.45


def setup_storm_sky(scene, horizon_color=(0.14, 0.24, 0.34, 1.0), zenith_color=(0.03, 0.06, 0.12, 1.0), mist_density=0.0):
    """Build dramatic gradient storm sky (no infinite world volume extinction)."""
    world = scene.world or bpy.data.worlds.new("EngineVidWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.02
    ramp.color_ramp.elements[0].color = horizon_color
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = zenith_color

    bg.inputs["Strength"].default_value = 1.6
    nt.links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


def setup_daylight_sky(scene, horizon_color=(0.55, 0.78, 0.98, 1.0), zenith_color=(0.16, 0.42, 0.85, 1.0)):
    """Vibrant stylized daylight gradient sky for blocky-story & outdoor scenes."""
    world = scene.world or bpy.data.worlds.new("EngineVidDayWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = horizon_color
    ramp.color_ramp.elements[1].position = 0.65
    ramp.color_ramp.elements[1].color = zenith_color

    bg.inputs["Strength"].default_value = 1.25
    nt.links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


def add_three_point_rim_rig(
    target=(0.0, 0.0, 1.2),
    key_energy=420.0,
    key_color=(1.0, 0.92, 0.80),
    fill_energy=85.0,
    fill_color=(0.55, 0.72, 1.0),
    rim_energy=320.0,
    rim_color=(0.45, 0.78, 1.0),
    sun_energy=2.5,
):
    """3-point + strong rim separation rig + directional SUN (weak fill preserves crisp shadows)."""
    created = []
    specs = [
        ("KeyLight", "AREA", (target[0] + 4.5, target[1] - 4.2, target[2] + 4.8), key_energy, key_color, 2.2),
        ("FillLight", "AREA", (target[0] - 5.2, target[1] - 3.5, target[2] + 2.4), fill_energy, fill_color, 3.8),
        ("RimLight", "AREA", (target[0] - 1.5, target[1] + 5.0, target[2] + 3.6), rim_energy, rim_color, 1.6),
    ]
    for name, ltype, loc, energy, color, size in specs:
        ldata = bpy.data.lights.new(name=name, type=ltype)
        ldata.energy = energy
        ldata.color = color
        if hasattr(ldata, "size"):
            ldata.size = size
        lobj = bpy.data.objects.new(name, ldata)
        lobj.location = loc
        bpy.context.collection.objects.link(lobj)
        if name == "FillLight":
            try:
                lobj.visible_glossy = False
            except Exception:
                pass

        # Aim at target
        dx = target[0] - loc[0]
        dy = target[1] - loc[1]
        dz = target[2] - loc[2]
        dist_xy = math.hypot(dx, dy)
        lobj.rotation_euler = (
            math.atan2(dist_xy, -dz),
            0.0,
            math.atan2(dy, dx) - math.pi / 2.0,
        )
        created.append(lobj)

    if sun_energy > 0:
        sdata = bpy.data.lights.new(name="DirectorSun", type="SUN")
        sdata.energy = sun_energy
        sdata.color = key_color
        sdata.angle = 0.08
        sobj = bpy.data.objects.new("DirectorSun", sdata)
        sobj.location = (target[0] + 6.0, target[1] - 6.0, target[2] + 10.0)
        sobj.rotation_euler = (0.68, 0.18, 0.65)
        bpy.context.collection.objects.link(sobj)
        created.append(sobj)
    return created


def setup_compositor(scene, glare_threshold=1.15, glare_mix=-0.68, dispersion=0.003):
    """Enable subtle Fog Glow glare & micro lens dispersion in Blender Compositor."""
    try:
        scene.use_nodes = True
        nt = scene.node_tree
        if nt is None:
            return
        nt.nodes.clear()
        rl = nt.nodes.new("CompositorNodeRLayers")
        comp = nt.nodes.new("CompositorNodeComposite")

        glare = nt.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "MEDIUM"
        glare.threshold = glare_threshold
        glare.mix = glare_mix
        glare.size = 7

        lens = nt.nodes.new("CompositorNodeLensdist")
        lens.inputs["Distort"].default_value = 0.0
        lens.inputs["Dispersion"].default_value = dispersion

        nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
        nt.links.new(glare.outputs["Image"], lens.inputs["Image"])
        nt.links.new(lens.outputs["Image"], comp.inputs["Image"])
    except Exception:
        pass
