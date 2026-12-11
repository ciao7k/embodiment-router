"""MuJoCo warehouse execution. Frames and verdicts come from mjData after mj_step."""
import math
import time
from threading import BoundedSemaphore
from uuid import uuid4

import numpy as np

from .models import Configuration, Frame, Run, TaskSpec

try:
    import mujoco
except ImportError:  # A deployed environment may omit the optional native wheel.
    mujoco = None

DT = 0.005
MAX_PHYSICS_STEPS = 6000
MAX_WALL_SECONDS = 10.0
FRAME_EVERY_STEPS = 20  # 10 Hz
MAX_FRAMES = 400
BLOCKED_WALL_X_M = 2.0
OBJECT_PICKUP_X_M = 1.0
OBJECT_HALF_M = 0.08
_RUN_SLOTS = BoundedSemaphore(2)


class PhysicsUnavailableError(RuntimeError):
    pass


class PhysicsBusyError(RuntimeError):
    pass


class PhysicsModelError(RuntimeError):
    pass


def available() -> bool:
    return mujoco is not None


def version() -> str | None:
    return mujoco.__version__ if mujoco is not None else None


def _one(config: Configuration, kind: str) -> dict | None:
    return next((module for module in config.modules if module["kind"] == kind), None)


def build_scene_xml(task: TaskSpec, config: Configuration, scenario: str = "nominal") -> str:
    """Build a small physical assembly from the validator-approved module snapshot.

    This bounded demonstrator supports goals <=10 m, assemblies <=3 m and <=60 kg,
    and individual module masses from 0.01 to 30 kg. Unsupported graphs fail
    explicitly; physical dimensions are never silently clamped.
    """
    if not 1 <= task.goal_distance_m <= 10:
        raise ValueError("MuJoCo model supports goal distance in [1, 10] m")
    if task.max_height_m is not None and not .1 <= task.max_height_m <= 3:
        raise ValueError("MuJoCo passage clearance must be in [0.1, 3] m")
    if not 0 < config.height_m <= 3 or not 0 < config.total_mass_kg <= 60:
        raise ValueError("MuJoCo model supports robot height in (0, 3] m and mass in (0, 60] kg")
    if not 0 <= config.camera_height_m <= 3:
        raise ValueError("MuJoCo model supports camera height in [0, 3] m")
    if any(not .01 <= float(m["mass_kg"]) <= 30 or not .01 <= float(m["height_m"]) <= 3
           for m in config.modules):
        raise ValueError("MuJoCo model supports module mass [0.01, 30] kg and height [0.01, 3] m")
    if not 0 <= float(task.payload_kg or 0) <= 20:
        raise ValueError("MuJoCo model supports object payload in [0, 20] kg")
    if task.payload_kg is not None and 0 < task.payload_kg < .01:
        raise ValueError("MuJoCo positive payload must be at least 0.01 kg")
    if scenario not in {"nominal", "blocked_path"}:
        raise ValueError("Unknown physics scenario")
    base = _one(config, "mobile_base")
    if base is None:
        raise ValueError("Validated configuration has no mobile base")
    base_h = float(base["height_m"])
    if not .1 <= base_h <= 3:
        raise ValueError("MuJoCo model supports base height in [0.1, 3] m")
    camera = _one(config, "camera")
    lift = _one(config, "camera_lift")
    gripper = _one(config, "gripper")
    sensor = _one(config, "obstacle_sensor")
    payload = float(task.payload_kg or 0)
    if payload > 0 and gripper is None:
        raise ValueError("Payload task requires a gripper")
    if payload > 0 and task.goal_distance_m < 2:
        raise ValueError("MuJoCo pickup scene requires goal distance >=2 m")
    if task.max_height_m is not None and task.goal_distance_m < 3.5:
        raise ValueError("MuJoCo passage scene requires goal distance >=3.5 m")
    camera_mass = float(camera["mass_kg"]) if camera else 0
    lift_mass = float(lift["mass_kg"]) if lift else 0
    gripper_mass = float(gripper["mass_kg"]) if gripper else 0
    sensor_mass = float(sensor["mass_kg"]) if sensor else 0
    body_mass = config.total_mass_kg - camera_mass - lift_mass - gripper_mass - sensor_mass
    if body_mass < .01:
        raise ValueError("MuJoCo model requires positive base assembly mass")
    goal = max(6.0, task.goal_distance_m + 0.5)

    sensor_xml = ""
    if sensor:
        h = float(sensor["height_m"])
        sensor_xml = (f'<geom name="sensor_geom" type="box" pos="-0.10 0 {base_h/2+h/2:.6f}" '
                      f'size="0.035 0.04 {h/2:.6f}" mass="{sensor_mass:.6f}" '
                      'rgba="0.3 0.9 0.85 1"/>')
    camera_xml = ""
    camera_actuator = ""
    if camera:
        cam_h = float(camera["height_m"])
        lift_h = float(lift["height_m"]) if lift else 0
        ext = float(lift["lift_extension_m"]) if lift else 0
        if ext > 2:
            raise ValueError("MuJoCo model supports lift extension <=2 m")
        joint = (f'<joint name="camera_lift" type="slide" axis="0 0 1" range="0 {ext:.6f}" '
                 'damping="6"/>') if lift and ext > 0 else ""
        camera_xml = (f'<body name="camera_carriage" pos="0 0 {base_h/2+lift_h:.6f}">'
                      f'{joint}<geom name="camera_geom" type="box" pos="0 0 {cam_h/2:.6f}" '
                      f'size="0.045 0.045 {cam_h/2:.6f}" mass="{camera_mass+lift_mass:.6f}" '
                      'rgba="0.24 0.48 0.95 1"/>'
                      f'<site name="camera_optic" pos="0 0 {cam_h:.6f}" size="0.01"/></body>')
        if joint:
            camera_actuator = ('<motor name="lift_drive" joint="camera_lift" '
                               'ctrlrange="-150 150" forcerange="-150 150"/>')
    gripper_xml = ""
    gripper_actuator = ""
    if gripper:
        # Grasp site starts at box-top height, while the base slides on x.
        gripper_xml = (f'<body name="gripper_carriage" pos="0.15 0.30 {0.16-base_h/2:.6f}">'
                       '<joint name="gripper_z" type="slide" axis="0 0 1" range="0 0.22" damping="3"/>'
                       f'<geom name="gripper_geom" type="sphere" size="0.025" mass="{gripper_mass:.6f}" '
                       'contype="0" conaffinity="0" rgba="0.98 0.67 0.23 1"/>'
                       '<site name="grasp_site" size="0.012"/></body>')
        gripper_actuator = ('<motor name="gripper_drive" joint="gripper_z" '
                            'ctrlrange="-150 150" forcerange="-150 150"/>')
    object_xml = ""
    weld_xml = ""
    if payload > 0:
        object_xml = (f'<body name="object" pos="{OBJECT_PICKUP_X_M} 0.30 {OBJECT_HALF_M}">'
                      '<freejoint/><geom name="object_geom" type="box" '
                      f'size="{OBJECT_HALF_M} {OBJECT_HALF_M} {OBJECT_HALF_M}" '
                      f'mass="{payload:.6f}" rgba="0.95 0.42 0.28 1"/>'
                      f'<site name="object_grasp" pos="0 0 {OBJECT_HALF_M}" size="0.012"/>'
                      '</body>')
        weld_xml = '<equality><weld name="grasp_weld" site1="grasp_site" site2="object_grasp" active="false"/></equality>'
    beam_xml = ""
    if task.max_height_m is not None:
        clearance = float(task.max_height_m)
        beam_xml = (f'<geom name="passage_beam" type="box" pos="2.5 0 {clearance+0.10:.6f}" '
                    'size="0.50 0.40 0.10" rgba="0.6 0.6 0.7 1"/>')
    wall_xml = ""
    if scenario == "blocked_path":
        wall_xml = (f'<geom name="blocked_wall" type="box" pos="{BLOCKED_WALL_X_M} 0 0.75" '
                    'size="0.10 0.45 0.75" rgba="0.9 0.2 0.2 1"/>')
    return f'''<mujoco model="embodiment_warehouse">
      <option timestep="{DT}" gravity="0 0 -9.81" integrator="Euler"/>
      <default><geom condim="3" friction="0.5 0.1 0.1"/></default>
      <worldbody>
        <light pos="2 -3 4" dir="-0.2 0.3 -1"/>
        <geom name="floor" type="plane" size="8 3 0.1" rgba="0.5 0.5 0.55 1"/>
        {beam_xml}{wall_xml}
        <body name="base" pos="0 0 {base_h/2:.6f}">
          <joint name="base_x" type="slide" axis="1 0 0" range="0 {goal:.6f}" damping="8"/>
          <geom name="base_geom" type="box" size="0.20 0.16 {base_h/2:.6f}"
                mass="{body_mass:.6f}" rgba="0.25 0.65 0.55 1"/>
          {sensor_xml}{camera_xml}{gripper_xml}
        </body>
        {object_xml}
      </worldbody>
      {weld_xml}
      <actuator>
        <motor name="base_drive" joint="base_x" ctrlrange="-150 150" forcerange="-150 150"/>
        {camera_actuator}{gripper_actuator}
      </actuator>
    </mujoco>'''


def build_model(task: TaskSpec, config: Configuration, scenario: str = "nominal"):
    if mujoco is None:
        raise PhysicsUnavailableError("mujoco-core is not installed")
    xml = build_scene_xml(task, config, scenario)
    try:
        return mujoco.MjModel.from_xml_string(xml)
    except Exception as exc:
        raise PhysicsModelError("MuJoCo could not compile the bounded warehouse model") from exc


def _simulate(task: TaskSpec, config: Configuration, battery: dict, scenario: str,
              drive_force_scale: float) -> Run:
    start = time.monotonic()
    model = build_model(task, config, scenario)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    base_joint = model.joint("base_x").id
    base_qpos = model.jnt_qposadr[base_joint]
    base_qvel = model.jnt_dofadr[base_joint]
    base_act = model.actuator("base_drive").id
    lift = _one(config, "camera_lift")
    lift_joint = model.joint("camera_lift").id if lift and float(lift.get("lift_extension_m", 0)) > 0 else None
    lift_qpos = model.jnt_qposadr[lift_joint] if lift_joint is not None else None
    lift_qvel = model.jnt_dofadr[lift_joint] if lift_joint is not None else None
    lift_act = model.actuator("lift_drive").id if lift_joint is not None else None
    gripper = _one(config, "gripper")
    grip_joint = model.joint("gripper_z").id if gripper else None
    grip_qpos = model.jnt_qposadr[grip_joint] if grip_joint is not None else None
    grip_qvel = model.jnt_dofadr[grip_joint] if grip_joint is not None else None
    grip_act = model.actuator("gripper_drive").id if gripper else None
    object_present = bool(task.payload_kg and task.payload_kg > 0)
    weld_id = model.equality("grasp_weld").id if object_present else None
    wall_ids = {model.geom("blocked_wall").id} if scenario == "blocked_path" else set()
    if task.max_height_m is not None:
        wall_ids.add(model.geom("passage_beam").id)
    object_body = model.body("object").id if object_present else None
    camera_site = model.site("camera_optic").id if _one(config, "camera") else None
    robot_geoms = {model.geom("base_geom").id}
    for name, enabled in (("sensor_geom", _one(config, "obstacle_sensor")),
                          ("camera_geom", camera_site is not None),
                          ("gripper_geom", gripper)):
        if enabled:
            robot_geoms.add(model.geom(name).id)
    frames: list[Frame] = []
    obstacle_seen = False
    max_obstacle_force = 0.0
    grasped_once = False
    released = False
    release_time = None
    energy_wh = float(battery.get("energy_wh", 0))
    failure = ""
    phase = "approaching_object" if object_present else "moving"
    physics_steps = 0
    goal = float(task.goal_distance_m)
    pickup_base_x = OBJECT_PICKUP_X_M - 0.15

    def robot_top_height() -> float:
        return max(float(data.geom_xpos[gid, 2] + model.geom_size[gid, 2])
                   if model.geom_type[gid] == mujoco.mjtGeom.mjGEOM_BOX else
                   float(data.geom_xpos[gid, 2] + model.geom_size[gid, 0])
                   for gid in robot_geoms)

    def snapshot(event: bool = False):
        if len(frames) >= MAX_FRAMES:
            return
        if not event and physics_steps % FRAME_EVERY_STEPS:
            return
        x = float(data.qpos[base_qpos])
        obj_x = float(data.body("object").xpos[0]) if object_present else None
        obj_z = float(data.body("object").xpos[2]) if object_present else None
        cam_z = float(data.site_xpos[camera_site, 2]) if camera_site is not None else 0.0
        robot_top = robot_top_height()
        contact = any(data.contact[i].geom1 in wall_ids or data.contact[i].geom2 in wall_ids
                      for i in range(data.ncon))
        frames.append(Frame(step=len(frames), x_m=round(x, 4), y_m=0.0,
                            robot_height_m=round(robot_top, 4), camera_height_m=round(cam_z, 4),
                            payload_kg=float(task.payload_kg or 0) if object_present and grasped_once and not released else 0,
                            phase=phase, time_s=round(float(data.time), 4),
                            object_x_m=round(obj_x, 4) if obj_x is not None else None,
                            object_z_m=round(obj_z, 4) if obj_z is not None else None,
                            lift_extension_m=round(float(data.qpos[lift_qpos]), 4) if lift_qpos is not None else None,
                            contact_count=int(data.ncon), obstacle_contact=contact,
                            grasp_active=bool(data.eq_active[weld_id]) if weld_id is not None else False))

    snapshot(event=True)
    for step in range(MAX_PHYSICS_STEPS):
        if time.monotonic() - start > MAX_WALL_SECONDS:
            failure = "MuJoCo wall-clock limit reached"
            phase = "timeout"
            snapshot(event=True)
            break
        if energy_wh < config.power_w * DT / 3600:
            failure = "Battery energy exhausted during MuJoCo simulation"
            phase = "energy_exhausted"
            snapshot(event=True)
            break
        x = float(data.qpos[base_qpos])
        velocity = float(data.qvel[base_qvel])
        if object_present and not grasped_once:
            target_x = pickup_base_x
        elif object_present and not released and grip_qpos is not None and data.qpos[grip_qpos] < .16:
            target_x = pickup_base_x
        elif object_present and not released:
            target_x = goal - .25
        else:
            target_x = goal
        force = np.clip(300 * (target_x - x) - 90 * velocity, -150, 150)
        data.ctrl[base_act] = float(force * drive_force_scale)
        if lift_act is not None:
            target_lift = float(lift["lift_extension_m"]) if task.min_camera_height_m is not None else 0
            lift_mass_total = float(_one(config, "camera")["mass_kg"]) + float(lift["mass_kg"])
            data.ctrl[lift_act] = float(np.clip(
                450 * (target_lift - data.qpos[lift_qpos]) - 60 * data.qvel[lift_qvel]
                + lift_mass_total * 9.81, -150, 150))
        if grip_act is not None:
            target_grip = .20 if grasped_once and not released else 0
            carried_mass = float(task.payload_kg or 0) if grasped_once and not released else 0
            data.ctrl[grip_act] = float(np.clip(
                500 * (target_grip - data.qpos[grip_qpos]) - 40 * data.qvel[grip_qvel]
                + (float(gripper["mass_kg"]) + carried_mass) * 9.81, -150, 150))
        try:
            mujoco.mj_step(model, data)
            mujoco.mj_forward(model, data)
        except Exception as exc:
            raise PhysicsModelError("MuJoCo stepping failed") from exc
        physics_steps = step + 1
        if (not np.isfinite(data.qpos).all() or not np.isfinite(data.qvel).all()
                or not np.isfinite(data.geom_xpos).all() or not np.isfinite(data.site_xpos).all()):
            raise PhysicsModelError("MuJoCo produced non-finite physical state")
        if any(w.number > 0 for w in data.warning):
            failure = "MuJoCo reported unstable or reset simulation state"
            phase = "unstable"
            snapshot(event=True)
            break
        energy_wh -= config.power_w * DT / 3600
        obstacle_contact = False
        for contact_index in range(data.ncon):
            contact = data.contact[contact_index]
            if contact.geom1 in wall_ids or contact.geom2 in wall_ids:
                obstacle_contact = True
                force_vec = np.zeros(6)
                mujoco.mj_contactForce(model, data, contact_index, force_vec)
                max_obstacle_force = max(max_obstacle_force, abs(float(force_vec[0])))
        if obstacle_contact and not obstacle_seen:
            obstacle_seen = True
            phase = "obstacle_contact"
            snapshot(event=True)
        x = float(data.qpos[base_qpos])
        velocity = float(data.qvel[base_qvel])
        if object_present and not grasped_once and abs(x - pickup_base_x) < .025 and abs(velocity) < .12:
            distance = float(np.linalg.norm(data.site("grasp_site").xpos - data.site("object_grasp").xpos))
            obj_speed = float(np.linalg.norm(data.cvel[object_body, 3:]))
            if distance < .045 and obj_speed < .15:
                data.eq_active[weld_id] = 1
                grasped_once = True
                phase = "grasped"
                snapshot(event=True)
        if object_present and grasped_once and not released and grip_qpos is not None:
            if data.qpos[grip_qpos] >= .16:
                phase = "carrying"
            if abs(x - (goal - .25)) < .04 and abs(velocity) < .12 and data.qpos[grip_qpos] >= .16:
                data.eq_active[weld_id] = 0
                released = True
                release_time = float(data.time)
                phase = "released"
                snapshot(event=True)
        elif object_present and released:
            phase = "settling"
        elif task.min_camera_height_m is not None:
            phase = "raising_camera" if x >= goal - .04 else "moving"
        elif not object_present:
            phase = "moving"
        snapshot()
        if obstacle_seen and scenario == "blocked_path" and data.time > 3 and abs(velocity) < .03 and x < goal - .5:
            failure = "Blocked by static wall contact before reaching the goal"
            phase = "blocked"
            snapshot(event=True)
            break
        if (object_present and released and release_time is not None
                and data.time - release_time > 1.2 and abs(x - goal) < .08 and abs(velocity) < .15):
            break
        if not object_present and x >= goal - .04 and abs(velocity) < .08:
            cam_z = float(data.site_xpos[camera_site, 2]) if camera_site is not None else 0
            if task.min_camera_height_m is None or cam_z >= task.min_camera_height_m:
                break
    else:
        failure = "MuJoCo simulation step limit reached"
        phase = "step_limit"
        snapshot(event=True)

    final_x = float(data.qpos[base_qpos])
    final_velocity = float(data.qvel[base_qvel])
    final_cam_z = float(data.site_xpos[camera_site, 2]) if camera_site is not None else 0.0
    object_x = float(data.body("object").xpos[0]) if object_present else None
    object_z = float(data.body("object").xpos[2]) if object_present else None
    object_y = float(data.body("object").xpos[1]) if object_present else None
    object_speed = float(np.linalg.norm(data.cvel[object_body, 3:])) if object_present else 0.0
    current_robot_height = robot_top_height()
    predicates = {
        "reached_goal": abs(final_x - goal) <= .08 and abs(final_velocity) < .15,
        "camera_height": task.min_camera_height_m is None or final_cam_z >= task.min_camera_height_m,
        "grasped": not object_present or grasped_once,
        "object_delivered": (not object_present or
                             (released and abs(object_x - goal) < .2 and
                              abs(object_y - .30) < .15 and
                              abs(object_z - OBJECT_HALF_M) < .06 and object_speed < .15)),
        "clearance": task.max_height_m is None or current_robot_height <= task.max_height_m + .005,
        "obstacle_clear": not obstacle_seen,
        "energy_safe": energy_wh >= -1e-9,
        "limits_safe": not failure,
    }
    success = all(predicates.values())
    if success:
        phase = "completed"
        reason = "MuJoCo final physical state satisfies all task predicates"
    else:
        reason = failure or next((f"Physical predicate failed: {key}" for key, ok in predicates.items() if not ok),
                                 "MuJoCo simulation failed")
    snapshot(event=True)
    metrics = {"distance_m": round(final_x, 4), "goal_distance_m": goal,
               "steps": len(frames) - 1, "final_x_m": round(final_x, 4),
               "energy_used_wh": round(float(battery.get("energy_wh", 0)) - energy_wh, 6),
               "energy_remaining_wh": round(max(0, energy_wh), 6),
               "physics_steps": physics_steps, "simulated_time_s": round(float(data.time), 4),
               "max_obstacle_force_n": round(max_obstacle_force, 4)}
    if object_y is not None:
        metrics["final_object_y_m"] = round(object_y, 4)
    return Run(id=str(uuid4()), status="succeeded" if success else "failed", frames=frames,
               metrics=metrics, reason=reason, engine="mujoco", engine_version=version(),
               scenario=scenario, model_description="Rail-mounted base and lift with contact physics and weld grasp",
               predicates=predicates)


def simulate_physics(task: TaskSpec, config: Configuration, battery: dict,
                     scenario: str = "nominal", drive_force_scale: float = 1.0) -> Run:
    if mujoco is None:
        raise PhysicsUnavailableError("mujoco-core 4.0.1 is not installed")
    if not math.isfinite(drive_force_scale) or not 0 <= drive_force_scale <= 1:
        raise ValueError("drive_force_scale must be between 0 and 1")
    if not _RUN_SLOTS.acquire(blocking=False):
        raise PhysicsBusyError("MuJoCo execution slots are busy")
    try:
        return _simulate(task, config, battery, scenario, drive_force_scale)
    finally:
        _RUN_SLOTS.release()
