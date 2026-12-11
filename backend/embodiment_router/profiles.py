"""Versioned assembly profiles and trusted, local validation implementations."""
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .manifest import DataIntegrityError
from .models import TaskSpec


class ProfileSlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=1, max_length=100)
    min_count: int = Field(ge=0, le=1)
    max_count: int = Field(ge=1, le=1)

    @model_validator(mode="after")
    def valid_range(self):
        if self.min_count > self.max_count:
            raise ValueError("Slot minimum exceeds maximum")
        return self


class AssemblyProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=100)
    version: int = Field(ge=1)
    slots: list[ProfileSlot] = Field(min_length=1, max_length=16)
    validator_id: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def valid_slots(self):
        kinds = [slot.kind for slot in self.slots]
        if len(kinds) != len(set(kinds)):
            raise ValueError("Duplicate profile slot kind")
        if self.validator_id not in VALIDATORS:
            raise ValueError("Unknown trusted profile validator")
        if (self.id, self.version, self.validator_id) not in SUPPORTED_PROFILES:
            raise ValueError("Unsupported profile ID, version and validator combination")
        return self


GROUND_PROFILE = {
    "id": "ground_mobile", "version": 1, "validator_id": "ground_mobile_v1",
    "slots": [
        {"kind": kind, "min_count": 1 if kind in {"mobile_base", "battery", "controller"} else 0,
         "max_count": 1}
        for kind in ("mobile_base", "battery", "controller", "camera", "camera_lift",
                     "gripper", "obstacle_sensor")
    ],
}


def validate_slots(profile: AssemblyProfile, chosen: list[dict],
                   chosen_by_kind: dict[str, list[dict]], check: Callable) -> None:
    profile_kinds = {slot.kind for slot in profile.slots}
    unsupported = [m["id"] for m in chosen if m["kind"] not in profile_kinds]
    check("profile_slots", not unsupported, unsupported, sorted(profile_kinds),
          "Selected module kinds must have a profile slot", unsupported)
    for slot in profile.slots:
        count = len(chosen_by_kind.get(slot.kind, []))
        check(f"slot_{slot.kind}", slot.min_count <= count <= slot.max_count,
              count, f"{slot.min_count}..{slot.max_count}", f"{slot.kind} slot count",
              [m["id"] for m in chosen_by_kind.get(slot.kind, [])])


def ground_mobile_checks(chosen: list[dict], chosen_by_kind: dict[str, list[dict]],
                         task: TaskSpec, check: Callable,
                         profile: AssemblyProfile) -> dict[str, float]:
    """Evaluate ground robot electrical, payload and geometric constraints."""
    validate_slots(profile, chosen, chosen_by_kind, check)
    batteries = chosen_by_kind.get("battery", [])
    battery = batteries[0] if len(batteries) == 1 else None
    battery_v = battery.get("voltage_v", 0) if battery else 0
    bad_voltage = [m["id"] for m in chosen if m["kind"] != "battery" and not (
        m.get("voltage_v", 0) == battery_v if m.get("voltage_v", 0) else
        m.get("voltage_min_v", 0) <= battery_v <= m.get("voltage_max_v", 0))]
    check("voltage", bool(battery) and not bad_voltage,
          {"battery_v": battery_v, "incompatible": bad_voltage}, "module input range",
          "Battery voltage must meet each module's declared input", bad_voltage)
    demand_w = sum(float(m.get("power_w", 0)) for m in chosen)
    capacity_w = float(battery.get("power_capacity_w", 0)) if battery else 0
    check("power", bool(battery) and demand_w <= capacity_w, demand_w, capacity_w,
          "Continuous battery output must cover demand", [m["id"] for m in chosen])

    bases = chosen_by_kind.get("mobile_base", [])
    base = bases[0] if len(bases) == 1 else None
    hardware_mass = sum(float(m.get("mass_kg", 0)) for m in chosen if m["kind"] != "mobile_base")
    payload = float(task.payload_kg or 0)
    base_rating = float(base.get("payload_capacity_kg", 0)) if base else 0
    check("base_payload", bool(base) and hardware_mass + payload <= base_rating,
          round(hardware_mass + payload, 3), base_rating,
          "Base must carry mounted hardware plus object", [m["id"] for m in chosen])
    grippers = chosen_by_kind.get("gripper", [])
    gripper = grippers[0] if len(grippers) == 1 else None
    grip_rating = float(gripper.get("grip_capacity_kg", 0)) if gripper else 0
    if payload > 0:
        check("grip_payload", bool(gripper) and payload <= grip_rating, payload, grip_rating,
              "Gripper must handle object payload", [gripper["id"]] if gripper else [])
    cameras = chosen_by_kind.get("camera", [])
    camera = cameras[0] if len(cameras) == 1 else None
    lifts = chosen_by_kind.get("camera_lift", [])
    lift = lifts[0] if len(lifts) == 1 else None
    if lift:
        camera_mass = float(camera.get("mass_kg", 0)) if camera else 0
        lift_rating = float(lift.get("max_supported_mass_kg", 0))
        check("lift_payload", bool(camera) and camera_mass <= lift_rating,
              camera_mass, lift_rating, "Lift must carry camera",
              [lift["id"]] + ([camera["id"]] if camera else []))

    base_height = float(base.get("height_m", 0)) if base else 0
    camera_height = (base_height +
                     (float(lift.get("height_m", 0)) + float(lift.get("lift_extension_m", 0))
                      if lift else 0) + float(camera.get("height_m", 0)) if camera else 0)
    attachment_heights = [float(m.get("height_m", 0)) for m in chosen
                          if m["kind"] in {"gripper", "obstacle_sensor"}]
    if camera:
        attachment_heights.append(float(camera.get("height_m", 0)) +
                                  (float(lift.get("height_m", 0)) +
                                   float(lift.get("lift_extension_m", 0)) if lift else 0))
    robot_height = base_height + (max(attachment_heights) if attachment_heights else 0)
    if task.min_camera_height_m is not None:
        check("camera_height", bool(camera) and camera_height >= task.min_camera_height_m,
              round(camera_height, 3), task.min_camera_height_m,
              "Camera must reach inspection height", [m["id"] for m in [camera, lift] if m])
    if task.max_height_m is not None:
        check("clearance", bool(base) and robot_height <= task.max_height_m,
              round(robot_height, 3), task.max_height_m,
              "Assembled height must fit passage", [m["id"] for m in chosen])
    return {"height_m": round(robot_height, 3),
            "total_mass_kg": round(hardware_mass +
                                   (float(base.get("mass_kg", 0)) if base else 0), 3),
            "power_w": demand_w, "camera_height_m": round(camera_height, 3),
            "payload_capacity_kg": base_rating}


VALIDATORS = {"ground_mobile_v1": ground_mobile_checks}
SUPPORTED_PROFILES = {("ground_mobile", 1, "ground_mobile_v1")}


def validated_profile(properties: dict) -> AssemblyProfile:
    try:
        return AssemblyProfile.model_validate(properties)
    except ValidationError as exc:
        raise DataIntegrityError(
            f"Invalid Relate AssemblyProfile manifest {properties.get('id', '<missing>')}: "
            f"{exc.error_count()} field error(s)") from exc
