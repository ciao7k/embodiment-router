"""Deterministic warehouse state machine; outcomes are derived from final state."""
from uuid import uuid4

from .models import Configuration, Frame, Run, TaskSpec

STEP_M = 0.5
STEP_S = 1.0
MAX_STEPS = 1000


def simulate(task: TaskSpec, config: Configuration, battery: dict) -> Run:
    position = 0.0
    carrying = 0.0
    picked = False
    released = False
    inspected = False
    failed = ""
    frames: list[Frame] = []
    energy_wh = float(battery.get("energy_wh", 0))
    target = task.goal_distance_m
    pickup_x = min(1.0, target / 2) if task.payload_kg else None
    phase = "start"

    def frame():
        frames.append(Frame(step=len(frames), x_m=round(position, 3), y_m=0.0,
                            robot_height_m=config.height_m, camera_height_m=config.camera_height_m,
                            payload_kg=carrying, phase=phase))

    frame()
    while position < target - 1e-9:
        if len(frames) > MAX_STEPS:
            failed = "Simulation step limit reached before the goal"
            phase = "step_limit"
            frame()
            break
        next_position = round(min(target, position + STEP_M), 6)
        step_energy = config.power_w * STEP_S / 3600
        if energy_wh + 1e-9 < step_energy:
            failed = "Battery energy exhausted before reaching the goal"
            phase = "energy_exhausted"
            frame()
            break
        if task.max_height_m is not None and 1.5 <= next_position <= 3.5 and config.height_m > task.max_height_m:
            failed = "Robot collided with low passage clearance"
            phase = "collision"
            frame()
            break
        energy_wh -= step_energy
        position = next_position
        phase = "moving"
        if pickup_x is not None and not picked and position >= pickup_x:
            if task.payload_kg is None or task.payload_kg > config.payload_capacity_kg:
                failed = "Object could not be picked up"
                phase = "pickup_failed"
                frame()
                break
            carrying = task.payload_kg
            picked = True
            phase = "picked_up"
        frame()
    if not failed and position >= target - 1e-9:
        if task.payload_kg:
            if picked and carrying == task.payload_kg:
                carrying = 0.0
                released = True
                phase = "released"
                frame()
            else:
                failed = "Object was not carried to destination"
        if task.min_camera_height_m is not None:
            if config.camera_height_m >= task.min_camera_height_m:
                inspected = True
                phase = "inspected"
                frame()
            else:
                failed = "Camera did not reach inspection target"
    reached = position >= target - 1e-9
    success = (not failed and reached and (not task.payload_kg or released)
               and (task.min_camera_height_m is None or inspected)
               and (task.max_height_m is None or config.height_m <= task.max_height_m))
    if not success and not failed:
        failed = "Final simulated state did not satisfy task predicates"
    metrics = {"distance_m": round(position, 3), "goal_distance_m": target,
               "steps": len(frames) - 1, "final_x_m": round(position, 3),
               "energy_used_wh": round(float(battery.get("energy_wh", 0)) - energy_wh, 4),
               "energy_remaining_wh": round(max(0.0, energy_wh), 4)}
    return Run(id=str(uuid4()), status="succeeded" if success else "failed",
               frames=frames, metrics=metrics, reason="Task predicates satisfied in simulated final state" if success else failed)
