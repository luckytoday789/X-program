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
from pxr import Usd, UsdGeom, UsdUtils, Gf, Vt, Sdf, UsdLux, UsdShade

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


class PoolEnvironment:
    """Optional Highbay+ session effects. Visual settings never write to the dynamics."""
    FOG = "/World/HighbayHaze"

    def __init__(self, preview):
        self.preview = preview
        self.root = self.subscription = self.layer = self.dynamics = None
        self.widgets = []
        self.flow, self.haze, self.aqua = 0., 0, False
        self.eye = None
        self.overrides = []
        self.created = []

    def draw(self):
        with ui.HStack(height=23, spacing=4) as self.optics:
            self.light_btn = ui.Button("", clicked_fn=self.light,
                tooltip="Visual only. Toggle cool lighting in this session.")
            self.haze_btn = ui.Button("", clicked_fn=self.fog,
                tooltip="Viewport approximation below the waterline: Off / Low / High.")
        with ui.HStack(height=23, spacing=4) as self.currents:
            ui.Label("Flow (physics)", width=105)
            self.widgets = [
                ui.Button(label, tooltip="STOP first. Steady world X current in m/s. Changes forces.",
                          clicked_fn=lambda v=v: self.current(v))
                for label, v in (("Still", 0.), ("+0.10 X", .1), ("-0.10 X", -.1))]
        self.refresh()

    def refresh(self):
        if not self.widgets:
            return
        self.optics.visible = self.currents.visible = self.root is not None
        self.light_btn.text = "Light   " + ("Aqua" if self.aqua else "Base")
        self.haze_btn.text = "Haze   " + ("Off", "Low", "High")[self.haze]
        for btn, v, name in zip(self.widgets, (0., .1, -.1), ("Still", "+0.10 X", "-0.10 X")):
            btn.text = ("* " if self.flow == v else "") + name

    def attach(self, stage):
        self.root = stage.GetRootLayer().identifier
        self.subscription = app.get_update_event_stream().create_subscription_to_pop(
            self.update, name="Highbay+ underwater preview")
        self.refresh()

    def detach(self):
        self.subscription = None
        self.restore_flow()
        stage = omni.usd.get_context().get_stage()
        if stage and self.root == stage.GetRootLayer().identifier:
            self.clear_layer(stage)
        self.created.clear()
        self.overrides.clear()
        self.layer = self.root = self.eye = None
        self.haze, self.aqua = 0, False
        self.refresh()

    def restore_flow(self):
        if self.dynamics is not None:
            self.dynamics.parameters = self.saved_parameters
        self.dynamics, self.flow = None, 0.

    def current(self, speed):
        panel = self.preview.panel
        if (not self.root or self.preview.busy or panel._timeline.is_playing()
                or speed not in (0., .1, -.1)):
            return self.preview.message("Press STOP before changing flow.", True)
        model = getattr(panel._scenario, "_hydrodynamics", None)
        if (panel._ctrl_mode != "Manual control" or panel._ego_benchmark is not None
                or model is None or model.environment is not None):
            return self.preview.message("Flow requires Manual control and EGO Off.", True)
        self.restore_flow()
        if speed:
            if any(model.parameters.get("current_world_m_s", ())):
                return self.preview.message("Existing current profile preserved.", True)
            # Copy on write. Never change the shared config or the controller's dict.
            self.saved_parameters = model.parameters
            model.parameters = dict(model.parameters, current_world_m_s=[speed, 0., 0.])
            self.dynamics, self.flow = model, speed
        self.refresh()
        self.preview.message(f"Physical flow X = {self.flow:+.2f} m/s. RUN to test.")

    def light(self):
        self.aqua = not self.aqua
        self.rebuild()

    def fog(self):
        self.haze = (self.haze + 1) % 3
        self.rebuild()

    def clear_layer(self, stage):
        # Editing the session sublayer stack invalidates live PhysX tensors.
        # Limit changes to our own preview prims and reversible color opinions.
        if self.layer:
            with Usd.EditContext(stage, self.layer):
                for path in self.created:
                    stage.RemovePrim(path)
                for attr, prior in self.overrides:
                    if attr:
                        if prior is None:
                            attr.Clear()
                        else:
                            attr.Set(prior)
        self.created.clear()
        self.overrides.clear()
        self.layer = self.eye = None

    def rebuild(self):
        stage = omni.usd.get_context().get_stage()
        if not stage or stage.GetRootLayer().identifier != self.root:
            return self.detach()
        self.clear_layer(stage)
        self.refresh()
        if not (self.haze or self.aqua):
            return
        try:
            self.layer = stage.GetSessionLayer()
            with Usd.EditContext(stage, self.layer):
                if self.aqua:
                    for container in ("Lights", "PreviewFill"):
                        group = stage.GetPrimAtPath("/World/scene/" + container)
                        if not group:
                            continue
                        for lamp in group.GetChildren():
                            attr = lamp.GetAttribute("inputs:color")
                            if attr and attr.Get() is not None:
                                spec = self.layer.GetAttributeAtPath(attr.GetPath())
                                self.overrides.append((attr, spec.default if spec else None))
                                attr.Set(Gf.Vec3f(.44,.83,1.0))
                    key = "/World/HighbayKey"
                    if stage.GetPrimAtPath(key):
                        raise ValueError("Reserved preview light path occupied")
                    self.created.append(key)
                    lamp = UsdLux.DistantLight.Define(stage, key)
                    lamp.AddRotateXYZOp().Set(Gf.Vec3f(18, 32, 45))
                    lamp.CreateIntensityAttr(.38)
                    lamp.CreateColorAttr(Gf.Vec3f(.34,.86,1.0))
                    lamp.CreateSpecularAttr(.12)
                if self.haze:
                    self.build_fog(stage)
                    self.move_fog(stage)
        except Exception:
            traceback.print_exc()
            self.clear_layer(stage)
            self.aqua, self.haze = False, 0
            self.refresh()
            self.preview.message("Optics unavailable. Base view restored.", True)

    def build_fog(self, stage):
        # Thin non-colliding shells provide distance-dependent contrast loss in Storm.
        # No camera filtering, fluid solver or vehicle geometry is modified.
        water = self.preview.panel._water_volume
        z0, z1 = water["bottom_z"], water["surface_z"]
        if stage.GetPrimAtPath(self.FOG):
            raise ValueError("Occupied preview path")
        self.created.append(self.FOG)
        group = UsdGeom.Xform.Define(stage, self.FOG)
        self.origin = group.AddTranslateOp()
        self.visibility = group.CreateVisibilityAttr()
        shell = UsdGeom.Mesh.Define(stage, self.FOG + "/Layers")
        points, faces = [], []
        segments, layers, spacing = 64, 48, .25
        for j in range(layers):
            radius = (j + .5) * spacing
            start = len(points)
            for i in range(segments):
                phi = math.tau * i / segments
                x, y = radius * math.cos(phi), radius * math.sin(phi)
                points.extend([(x,y,z0), (x,y,z1)])
                a, b = start+2*i, start+2*((i+1)%segments)
                faces.extend([a, a+1, b+1, b])
        shell.CreatePointsAttr(points)
        shell.CreateFaceVertexCountsAttr([4] * (segments * layers))
        shell.CreateFaceVertexIndicesAttr(faces)
        shell.CreateSubdivisionSchemeAttr("none")
        shell.CreateDoubleSidedAttr(True)
        mat = UsdShade.Material.Define(stage, self.FOG + "/WaterColor")
        shader = UsdShade.Shader.Define(stage, self.FOG + "/WaterColor/Surface")
        shader.CreateIdAttr("UsdPreviewSurface")
        T = Sdf.ValueTypeNames
        shader.CreateInput("diffuseColor", T.Color3f).Set(Gf.Vec3f(0))
        shader.CreateInput("emissiveColor", T.Color3f).Set(Gf.Vec3f(.00024,.00175,.0022) * self.haze)
        shader.CreateInput("roughness", T.Float).Set(1.)
        extinction = (.0, .075, .20)[self.haze]
        shader.CreateInput("opacity", T.Float).Set(1-math.exp(-extinction*spacing))
        mat.CreateSurfaceOutput().ConnectToSource(shader.CreateOutput("surface", T.Token))
        UsdShade.MaterialBindingAPI.Apply(shell.GetPrim()).Bind(mat)

    def move_fog(self, stage):
        from omni.kit.viewport.utility import get_active_viewport
        view = get_active_viewport()
        camera = stage.GetPrimAtPath(view.camera_path) if view else None
        pos = UsdGeom.XformCache().GetLocalToWorldTransform(camera).ExtractTranslation() if camera else None
        if pos is not None and pos == self.eye:
            return
        self.eye = pos
        panel = self.preview.panel
        inside = (pos is not None and panel._water_volume and pos[2] >= panel._water_volume["bottom_z"]
                  and panel._scenario._is_inside_water(pos))
        with Usd.EditContext(stage, self.layer):
            self.visibility.Set("inherited" if inside else "invisible")
            if inside:
                self.origin.Set(Gf.Vec3d(pos[0],pos[1],0))

    def update(self, event):
        stage = omni.usd.get_context().get_stage()
        if not stage or stage.GetRootLayer().identifier != self.root:
            return self.detach()
        panel = self.preview.panel
        if self.dynamics and self.dynamics is not getattr(panel._scenario, "_hydrodynamics", None):
            self.restore_flow()
            self.refresh()
        if self.haze:
            try:
                self.move_fog(stage)
            except Exception:
                traceback.print_exc()
                self.haze = 0
                self.rebuild()


class Preview:
    def __init__(self):
        self.environment = PoolEnvironment(self)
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
                self.environment.draw()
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
                self.message("Select a pool, then press LOAD.")
            btn = panel._load_btn
            load_original = btn._on_clicked_fn_wrapper

            setup_original = btn.setup_scene_fn

            def setup():
                # Avoid individually deleting thousands of referenced descendants
                # during OceanSim clear_stage. Only detach our own temporary roots.
                stage = omni.usd.get_context().get_stage()
                if not stage or not stage.GetRootLayer().anonymous:
                    raise RuntimeError("Start from a new, unsaved simulation stage.")
                self.environment.detach()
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
                        self.environment.attach(stage)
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
    if test_output and os.environ.get("XPRO_CHECK_ENV") == "1" and pool == plus_scene:
        await check_environment(preview, panel, view, ctx)
    elif test_output:
        await capture(panel, view)
        if os.environ.get("XPRO_TEST_RUN") == "1":
            btn = panel._scenario_state_btn
            btn.trigger_click_if_a_state()
            await frames(55)
            print("RUN CHECK", panel._timeline.is_playing(), panel._timeline.get_current_time(), panel._spawn_rigid_prim.get_world_pose()[0], flush=True)
            btn.trigger_click_if_b_state()
            await frames(6)
            print("STOP CHECK", panel._timeline.is_playing(), btn.get_current_text(), flush=True)


async def check_environment(preview, panel, view, ctx):
    """Opt-in local regression for the standard asset in a fresh Kit process."""
    import numpy as np
    from omni.kit.viewport.utility import capture_viewport_to_file
    out=Path(test_output)
    env=preview.environment
    stage=ctx.get_stage()
    model=panel._scenario._hydrodynamics
    orig=model.parameters
    print("TEST loaded",env.root,env.flow,env.haze,env.aqua,flush=True)
    assert env.root and env.flow==0 and not env.haze and not env.aqua and env.layer is None
    for i,name in enumerate(("base","aqua","low","high","reset")):
        if i==1:env.light()
        if i>=2:env.fog()
        if i==4:env.light()
        await frames(12)
        print("TEST VIEW",name,env.aqua,env.haze,env.eye,env.visibility.Get() if env.haze else "-",flush=True)
        job=capture_viewport_to_file(view,str(out/(name+".png")))
        await frames(9)
        assert model.parameters is orig
    assert not env.layer
    async def run_flow(speed,n):
        env.current(speed)
        assert env.flow==speed
        btn=panel._scenario_state_btn
        btn.trigger_click_if_a_state()
        await frames(12)
        env.current(.1 if not speed else 0.)
        assert env.flow==speed and panel._timeline.is_playing()
        start=panel._spawn_rigid_prim.get_world_pose()[0].copy()
        await frames(n)
        stop=panel._spawn_rigid_prim.get_world_pose()[0].copy()
        actual=model.diagnostics["current_world_m_s"]
        print("TEST FLOW",speed,actual.tolist(),(stop-start).tolist(),model.diagnostics["drag"][:3].tolist(),flush=True)
        btn.trigger_click_if_b_state()
        await frames(6)
        assert np.allclose(actual,[speed,0,0])
        assert abs(stop[0]-start[0])<1e-5 if speed==0 else (stop[0]-start[0])*speed>0
    for speed in (0.,.1,-.1,0.):
        await run_flow(speed,24)
    assert model.parameters is orig
    env.current(.1)
    env.light()
    env.fog()
    await frames(4)
    preview.select(original_scene)
    panel._load_btn._on_clicked_fn_wrapper()
    await preview.busy
    await frames(10)
    assert env.root is None and env.flow==0 and not env.layer and not env.optics.visible
    assert not stage.GetPrimAtPath(env.FOG) and model.parameters is orig
    print("TEST RELOAD",panel._scenario._hydrodynamics.parameters["current_world_m_s"],flush=True)
    (out/"passed.txt").write_text("PASS: light, haze, current, still, original")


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
