"""Local Highbay preview and work-copy editor with Kit's Storm viewport."""
import asyncio
import gc
import os
import traceback
from pathlib import Path

import omni.kit.app
import omni.usd
import carb.settings
import omni.appwindow
import omni.ui as ui
import json
import math
from pxr import Usd, UsdGeom, UsdUtils, Gf, Vt

app = omni.kit.app.get_app()
ext = Path(os.environ["XPRO_TEST_POOL"])
manual = os.environ.get("XPRO_MODE") == "manual"
pool = None if manual else Path(os.environ["XPRO_SCENE"])
test_output = os.environ.get("XPRO_CAPTURE_DIR")


async def frames(count):
    for _ in range(count):
        await app.next_update_async()


def preview_lighting(stage, root="/World/scene"):
    # Storm and RTX use different light responses. Only author session opinions.
    with Usd.EditContext(stage, stage.GetSessionLayer()):
        for prim in stage.Traverse():
            if not str(prim.GetPath()).startswith(root + "/Lights/"):
                continue
            kind = prim.GetTypeName()
            if kind == "DomeLight":
                UsdGeom.Imageable(prim).MakeInvisible()
            elif kind in ("SphereLight", "DistantLight"):
                prim.GetAttribute("inputs:specular").Set(0.0)
                prim.GetAttribute("inputs:intensity").Set(2.0 if kind == "SphereLight" else 1.0)


base = Path.home() / "xpro"
plus_scene = base / "pools/highbay-plus/Platform.final.usd"
work_scene = base / "pools/work/Platform.final.usd"
original_scene = ext / "data/Platform_new/Platform.final.usd"
prefs_file = (Path(test_output) if test_output else base) / ".pool-preview.json"
profiles = {"Smooth": (960, 540, 30), "Daily": (1280, 720, 30), "Detail": (1920, 1080, 20)}
entries = ("platform.final.usd", "platform_black_water.usda")


def check_pool(value):
    if not value.strip():
        raise ValueError("Choose a pool before LOAD.")
    path = Path(value.strip().replace("\\", "/")).expanduser()
    if path.name.lower() not in entries:
        raise ValueError("Select Platform.final.usd or Platform_black_water.usda.")
    if not path.is_absolute() or not path.is_file() or not path.stat().st_size:
        raise ValueError("Missing or empty USD. Browse to the pool again.")
    layers, assets, missing = UsdUtils.ComputeAllDependencies(str(path))
    if missing:
        raise ValueError(f"Missing dependency: {Path(missing[0]).name}")
    if not layers:
        raise ValueError("No readable USD layers.")
    for filename in [l.realPath for l in layers] + list(assets):
        asset = Path(filename)
        if not asset.is_file() or not asset.stat().st_size or not os.access(asset, os.R_OK):
            raise ValueError(f"Missing or empty asset: {asset.name}")
    stage = Usd.Stage.Open(str(path))
    root = stage.GetDefaultPrim()
    if not root or not root.IsActive():
        raise ValueError("Pool USD needs an active defaultPrim.")
    if UsdGeom.GetStageUpAxis(stage) != "Z" or not math.isclose(UsdGeom.GetStageMetersPerUnit(stage), 1):
        raise ValueError("Use a Z-up pool in meters.")
    for prim in Usd.PrimRange(root):
        z, bottom, boundary = [prim.GetAttribute("oceansim:water:" + k).Get()
                               for k in ("surfaceZ", "bottomZ", "boundaryXY")]
        if z is None or bottom is None or not boundary:
            continue
        transform = UsdGeom.XformCache().GetLocalToWorldTransform(prim)
        xy = [transform.Transform(Gf.Vec3d(p[0], p[1], z)) for p in boundary]
        area2 = sum(xy[i-1][0]*p[1] - p[0]*xy[i-1][1] for i, p in enumerate(xy))
        heights = [transform.Transform(Gf.Vec3d(0, 0, h))[2] for h in (z, bottom)]
        if (len(xy) >= 3 and abs(area2) > 1e-8 and heights[0] > heights[1]
                and all(math.isfinite(n) for n in [area2, *heights])):
            print("Pool checked", len(layers), "layers", len(assets), "assets", flush=True)
            return path
        raise ValueError("Invalid water depth or boundary.")
    raise ValueError("No Highbay water metadata in defaultPrim.")


class WaterRipples:
    """Highbay+ only. Animate the material UVs in the session, never the physics mesh."""
    def __init__(self):
        self.enabled = True
        self.button = self.subscription = self.attr = None
        self.root = self.last_time = None

    def draw(self):
        self.button = ui.Button("", height=22, clicked_fn=self.toggle,
            tooltip="Highbay+ only. RUN animates the water material. STOP freezes it. Turn off for static images.")
        self.refresh()

    def refresh(self):
        if self.button is not None:
            self.button.visible = self.root is not None
            self.button.text = "Water ripples   ON   (RUN)" if self.enabled else "Water ripples   OFF"

    def detach(self):
        self.subscription = None
        if self.attr:
            try:
                stage = self.attr.GetPrim().GetStage()
                with Usd.EditContext(stage, stage.GetSessionLayer()):
                    self.attr.Clear()
            except Exception as exc:
                print("Water preview ended:", exc, flush=True)
        self.root = self.last_time = self.attr = None
        self.refresh()

    def toggle(self):
        self.enabled = not self.enabled
        self.refresh()
        self.last_time = None
        if self.attr and not self.enabled:
            stage = self.attr.GetPrim().GetStage()
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                self.attr.Clear()

    def attach(self, stage, timeline):
        try:
            import numpy as np
            mesh = stage.GetPrimAtPath("/World/scene/Water/Surface")
            uv_attr = mesh.GetAttribute("primvars:st")
            # Never replace session edits from another tool.
            if stage.GetSessionLayer().GetAttributeAtPath(uv_attr.GetPath()):
                return
            uv = np.array(uv_attr.Get(), dtype=np.float32, copy=True)
            if uv.ndim != 2 or uv.shape[1] != 2 or len(uv) != len(mesh.GetAttribute("points").Get()):
                return
            # Several crossing gravity waves. Map their slopes to optical offsets
            # on the 16 m by 8 m reflection texture. No displacement or forces.
            wavelength = np.array([2.43, 1.94, 1.58, 1.31, 1.18, .96, .83, .74, .64, .55], dtype='f')
            angle = np.deg2rad(np.array([18, 112, 206, -67, 46, 157, 80, -119, 8, -43], dtype='f'))
            k = 2 * np.pi / wavelength
            self.speed = np.sqrt(9.81 * k * np.tanh(k * .85))
            a, b = np.cos(angle), np.sin(angle)
            phase0 = np.array([.7, 4.2, 2., 3.3, 1., 5.9, .4, 5., 3.8, 2.8], dtype='f')
            self.phase = (uv[:, :1] * (16 * k * a) + uv[:, 1:] * (8 * k * b) + phase0)
            amp = np.array([.040, .037, .031, .026, .022, .019, .015, .013, .010, .008], dtype='f')
            self.gain = np.stack([a * amp / 16, b * amp / 8], axis=1)
            self.base_uv, self.uv = uv, np.empty_like(uv)
            self.scratch = np.empty_like(self.phase)
            self.attr, self.timeline = uv_attr, timeline
            self.root = stage.GetRootLayer().identifier
            self.last_time = None
            self.subscription = app.get_update_event_stream().create_subscription_to_pop(
                self.update, name="Highbay+ reflection preview")
            self.refresh()
        except Exception:
            traceback.print_exc()
            self.detach()

    def update(self, event):
        try:
            stage = omni.usd.get_context().get_stage()
            if not self.attr or not stage or stage.GetRootLayer().identifier != self.root:
                self.detach()
                return
            if not self.enabled or not self.timeline.is_playing():
                return
            t = self.timeline.get_current_time()
            if t == self.last_time:
                return
            self.sample(stage, t)
            self.last_time = t
        except Exception:
            traceback.print_exc()
            self.detach()

    def sample(self, stage, t):
        import numpy as np
        np.subtract(self.phase, np.remainder(self.speed.astype(float) * t, math.tau).astype('f'), out=self.scratch)
        np.cos(self.scratch, out=self.scratch)
        np.matmul(self.scratch, self.gain, out=self.uv)
        self.uv += self.base_uv
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            self.attr.Set(Vt.Vec2fArray.FromNumpy(self.uv))


class Preview:
    def __init__(self):
        self.ripples = WaterRipples()
        self.loaded_root = None
        self.last = None
        self.status = self.badge = self.dialog = self.busy = None
        self.quality = "Daily"
        try:
            data = json.loads(prefs_file.read_text())
            if data.get("quality") in profiles:
                self.quality = data["quality"]
            last = Path(data.get("last", ""))
            if last.is_absolute() and last.name.lower() in entries and last.is_file():
                self.last = last
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        self.apply_quality(self.quality, save=False)

    def save(self):
        try:
            tmp = prefs_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"quality": self.quality, "last": str(self.last or "")}))
            tmp.replace(prefs_file)
        except OSError as exc:
            print("Preview preferences not saved", exc, flush=True)

    def apply_quality(self, name, save=True):
        from omni.kit.viewport.utility import get_active_viewport
        w, h, fps = profiles[name]
        get_active_viewport().set_texture_resolution((w, h))
        settings = carb.settings.get_settings()
        settings.set_bool("/app/runLoops/main/rateLimitEnabled", True)
        settings.set_int("/app/runLoops/main/rateLimitFrequency", fps)
        self.quality = name
        if self.badge is not None:
            self.badge.text = f"PXR    {name}    {w} x {h}    {fps} FPS target"
        if save:
            self.save()

    def message(self, text, error=False):
        print("Pool preview:", text, flush=True)
        self.status.text = text
        self.status.tooltip = text
        self.status.set_style({"color": 0xff80aaff if error else 0xffb7e6ad})

    def select(self, path):
        if self.busy or self.panel._timeline.is_playing():
            return self.message("Wait for LOAD or press STOP first.", True)
        self.panel._USD_path_field.set_value(str(path))
        self.message("Selected " + path.parent.name + " / " + path.name + "   -   press LOAD")

    def browse(self):
        from omni.kit.window.filepicker import FilePickerDialog
        folder = self.last.parent if self.last and self.last.parent.is_dir() else work_scene.parent

        def close(*args):
            self.dialog.hide()
            self.dialog = None

        def selected(filename, directory):
            if not filename:
                return
            close()
            self.select(Path(directory) / filename)

        if self.dialog is not None:
            self.dialog.show()
        else:
            self.dialog = FilePickerDialog(
                "Choose a Highbay pool", current_directory=str(folder),
                allow_multi_selection=False, apply_button_label="Select",
                click_apply_handler=selected, click_cancel_handler=close,
                item_filter_fn=lambda item: item.is_folder or Path(item.path).name.lower() in entries,
            )

    def attach(self, panel):
        self.panel = panel
        build_original = panel.build_ui

        def build():
            with ui.VStack(height=0, spacing=4):
                self.badge = ui.Label("", height=20)
                with ui.HStack(height=24, spacing=4):
                    for name, (_, h, _) in profiles.items():
                        ui.Button(f"{name} {h}p", clicked_fn=lambda key=name: self.apply_quality(key))
                with ui.HStack(height=24, spacing=4):
                    ui.Button("Work copy", tooltip=str(work_scene), clicked_fn=lambda: self.select(work_scene))
                    if plus_scene.is_file():
                        ui.Button("Highbay+", tooltip="PXR water and lighting preview. Select, then LOAD.", clicked_fn=lambda: self.select(plus_scene))
                    ui.Button("Original", tooltip=str(original_scene), clicked_fn=lambda: self.select(original_scene))
                self.ripples.draw()
                self.status = ui.Label("", height=32, word_wrap=True)
            self.apply_quality(self.quality, save=False)
            build_original()
            panel.wrapped_ui_elements[3].set_value(True)
            panel._on_baro_checkbox_click_fn(True)
            field = panel._USD_path_field
            field.file_picker_btn.set_clicked_fn(self.browse)
            if manual and self.last:
                self.select(self.last)
            else:
                self.message("Choose Work copy, Original or a file, then press LOAD.")
            btn = panel._load_btn
            load_original = btn._on_clicked_fn_wrapper

            setup_original = btn.setup_scene_fn

            def setup():
                # Avoid individually deleting thousands of referenced descendants
                # during OceanSim clear_stage. Only detach our own temporary roots.
                stage = omni.usd.get_context().get_stage()
                if not stage or not stage.GetRootLayer().anonymous:
                    raise RuntimeError("Start from a new, unsaved simulation stage.")
                self.ripples.detach()
                if self.loaded_root == stage.GetRootLayer().identifier:
                    for layer in (stage.GetSessionLayer(), stage.GetRootLayer()):
                        if layer.anonymous:
                            with Usd.EditContext(stage, layer):
                                for path in ("/World/scene", "/World/rob", "/World/aerial_drone"):
                                    if layer.GetPrimAtPath(path):
                                        stage.RemovePrim(path)
                setup_original()

            btn.set_setup_scene_fn(setup)

            def guarded():
                if self.busy or panel._timeline.is_playing():
                    return self.message("Wait for LOAD or press STOP first.", True)
                stage = omni.usd.get_context().get_stage()
                if not stage or not stage.GetRootLayer().anonymous:
                    return self.message("Use File > New before loading a pool.", True)
                try:
                    path = check_pool(field.get_value())
                except Exception as exc:
                    return self.message((str(exc).strip() or "Check pool USD.").splitlines()[0][:110], True)
                self.message("Loading " + path.name + " ...")
                field.set_value(str(path))
                field.enabled = False
                load_original()
                self.busy = btn._load_task

                def finished(task):
                    self.busy = None
                    if panel._load_btn is not btn:
                        return
                    field.enabled = True
                    if task.cancelled() or task.exception() or not panel._reset_btn.enabled or panel._water_volume is None:
                        return self.message("LOAD failed. Check the Isaac Sim console.", True)
                    self.loaded_root = stage.GetRootLayer().identifier
                    preview_lighting(stage)
                    if path == plus_scene:
                        self.ripples.attach(stage, panel._timeline)
                    if manual:
                        self.last = path
                        self.save()
                    self.message("Loaded " + path.parent.name + " / " + path.name + "   -   ready to RUN")
                self.busy.add_done_callback(finished)

            btn._on_clicked_fn_wrapper = guarded
            btn.button.set_clicked_fn(guarded)
        panel.build_ui = build


async def load():
    await frames(8)
    window = omni.appwindow.get_default_app_window()
    if window and not window.is_maximized():
        window.maximize_window()
    await frames(20)
    ctx = omni.usd.get_context()
    if ctx.get_stage() is None:
        await ctx.new_stage_async()
    if ctx.get_stage().GetRootLayer().realPath:
        raise RuntimeError("Please start with a new empty stage.")
    from omni.kit.viewport.utility import get_active_viewport
    view = get_active_viewport()
    preview = Preview()
    if os.environ.get("XPRO_MODE") == "edit":
        import numpy as np
        from isaacsim.core.utils.viewports import set_camera_view
        ok, error = await ctx.open_stage_async(str(pool))
        if not ok:
            raise RuntimeError(error)
        await frames(10)
        stage = ctx.get_stage()
        root = stage.GetDefaultPrim()
        if not root or Path(stage.GetRootLayer().realPath).resolve() != pool:
            raise RuntimeError("Check the working copy and defaultPrim.")
        preview_lighting(stage, str(root.GetPath()))
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            set_camera_view(eye=np.array([12.02,3.15,2.9]), target=np.array([5.72,1.30,0.20]))
        print("EDIT READY", pool, "root layer dirty", stage.GetRootLayer().dirty, flush=True)
        if test_output:
            from omni.kit.viewport.utility import capture_viewport_to_file
            await frames(50)
            job = capture_viewport_to_file(view, str(Path(test_output)/"edit.png"))
            await frames(25)
        return
    manager = app.get_extension_manager()
    matches = [item["id"] for item in manager.get_extensions() if item["id"].startswith("OceanSim-Highbay-") and Path(manager.get_extension_path(item["id"])).resolve() == ext.resolve()]
    if len(matches) != 1:
        raise RuntimeError("Unable to identify the Highbay extension.")
    manager.set_extension_enabled_immediate(matches[0], True)
    await frames(10)
    from isaacsim.oceansim.modules.SensorExample_python.extension import Extension
    instance = next(obj for obj in gc.get_objects() if type(obj) is Extension and hasattr(obj, "ui_builder"))
    panel = instance.ui_builder
    preview.attach(panel)
    if not instance._window.visible:
        instance._menu_callback()
    await frames(12)
    if not manual:
        panel._USD_path_field.set_value(str(pool))
    assert not (panel._use_sonar or panel._use_camera or panel._use_DVL) and panel._ego_layout == "Off"
    if manual:
        print("OceanSim manual ready | Sensor Example → Path to USD → LOAD", flush=True)
        if test_output:
            stage = ctx.get_stage()
            assert instance._window.visible and manager.is_extension_enabled(matches[0])
            assert panel._USD_path_field.get_value() == str(preview.last or "") and panel._load_btn._load_task is None
            assert not stage.GetPrimAtPath("/World/scene") and not stage.GetPrimAtPath("/World/rob")
            assert not panel._timeline.is_playing()
            result = Path(test_output) / "manual-ready.txt"
            result.write_text(f"{matches[0]} enabled, Sensor Example visible, no scene or ROV, paused, maximized={window.is_maximized()}, quality={preview.quality}, path={preview.last}")
        return
    panel._load_btn._on_clicked_fn_wrapper()
    if preview.busy is None:
        raise RuntimeError(preview.status.text)
    await preview.busy
    if not panel._reset_btn.enabled or panel._baro is None or panel._water_volume is None:
        raise RuntimeError("OceanSim LOAD failed. See the Kit log.")
    await frames(15)
    panel._clear_selection()
    print("Highbay LOAD OK, Barometer only, PXR viewport", panel._robot_spawn, flush=True)
    if test_output:
        await capture(panel, view)
        if os.environ.get("XPRO_TEST_RUN") == "1":
            btn = panel._scenario_state_btn
            btn.trigger_click_if_a_state()
            await frames(55)
            print("RUN CHECK", panel._timeline.is_playing(), panel._timeline.get_current_time(), panel._spawn_rigid_prim.get_world_pose()[0], flush=True)
            btn.trigger_click_if_b_state()
            await frames(6)
            print("STOP CHECK", panel._timeline.is_playing(), btn.get_current_text(), flush=True)


async def capture(panel, view):
    from omni.kit.viewport.utility import capture_viewport_to_file
    from isaacsim.core.utils.viewports import set_camera_view
    import numpy as np
    center = np.asarray(panel._robot_spawn).copy()
    center[2] = panel._water_volume["surface_z"]
    for name, offset in [("rov",None), ("length",[6.3,1.85,2.7]), ("corner",[5.75,-2.3,2.55]), ("side",[-5.55,1.55,2.3])]:
        if offset:
            set_camera_view(eye=center+np.array(offset), target=center)
        await frames(50)
        dest = Path(test_output)/(name+".png")
        job = capture_viewport_to_file(view, str(dest))
        await frames(20)
        print("Preview captured", dest, dest.stat().st_size, flush=True)


async def main():
    try:
        await load()
    except Exception:
        traceback.print_exc()
    finally:
        if test_output:
            await omni.usd.get_context().close_stage_async()
            await frames(5)
            app.post_quit()


asyncio.ensure_future(main())
