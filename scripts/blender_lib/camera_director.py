"""Multi-shot Camera Director (1.6-2.2s cuts, push-in, handheld breathing & impact trauma)."""

import math
import bpy


def setup_director_camera(scene, name="DirectorCam", lens=38.0):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.clip_start = 0.05
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new(name, cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    target = bpy.data.objects.new(name + "_Target", None)
    target.empty_display_type = "SPHERE"
    target.empty_display_size = 0.2
    bpy.context.collection.objects.link(target)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    return cam_obj, target


def animate_shots(cam_obj, target, shots, fps=30, trauma_events=None):
    """Animate discrete camera cuts (1.6-2.2s) with smooth push-in & handheld breathing.
    shots: list of dicts:
      { start_s, end_s, cam_start, cam_end, target_start, target_end, lens_start, lens_end }
    trauma_events: list of dicts { time_s, amplitude=0.03, decay=0.25 }
    """
    trauma_events = trauma_events or []
    for idx, sh in enumerate(shots):
        f0 = int(round(sh["start_s"] * fps))
        f1 = max(f0 + 1, int(round(sh["end_s"] * fps)))
        for f in range(f0, f1 + 1):
            u = (f - f0) / float(f1 - f0)
            # Smooth ease-out push-in
            ease = 1.0 - (1.0 - u) ** 2
            cx = sh["cam_start"][0] + (sh["cam_end"][0] - sh["cam_start"][0]) * ease
            cy = sh["cam_start"][1] + (sh["cam_end"][1] - sh["cam_start"][1]) * ease
            cz = sh["cam_start"][2] + (sh["cam_end"][2] - sh["cam_start"][2]) * ease

            t = f / float(fps)
            # Subtle handheld breathing
            cx += 0.012 * math.sin(t * 2.1 + idx)
            cz += 0.010 * math.cos(t * 1.7 + idx)

            # Damped impact trauma shake
            for tr in trauma_events:
                dt = t - tr["time_s"]
                if 0.0 <= dt <= tr.get("decay", 0.30):
                    amp = tr.get("amplitude", 0.035) * math.exp(-dt * 9.0)
                    cx += amp * math.sin(dt * 75.0)
                    cz += amp * math.cos(dt * 83.0)

            cam_obj.location = (cx, cy, cz)
            cam_obj.keyframe_insert(data_path="location", frame=f)

            tx = sh["target_start"][0] + (sh["target_end"][0] - sh["target_start"][0]) * ease
            ty = sh["target_start"][1] + (sh["target_end"][1] - sh["target_start"][1]) * ease
            tz = sh["target_start"][2] + (sh["target_end"][2] - sh["target_start"][2]) * ease
            target.location = (tx, ty, tz)
            target.keyframe_insert(data_path="location", frame=f)

            l0 = sh.get("lens_start", 38.0)
            l1 = sh.get("lens_end", l0)
            cam_obj.data.lens = l0 + (l1 - l0) * ease
            cam_obj.data.keyframe_insert(data_path="lens", frame=f)
