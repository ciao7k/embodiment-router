"""Validate untrusted graph properties before physical calculations."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class DataIntegrityError(RuntimeError):
    pass


class ModuleManifest(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=100)
    label: str
    kind: Literal["mobile_base", "camera", "camera_lift", "gripper", "obstacle_sensor", "battery", "controller"]
    available: bool
    cost: float = Field(ge=0)
    mass_kg: float = Field(ge=0)
    height_m: float = Field(ge=0)
    power_w: float = Field(ge=0)
    voltage_v: float = Field(ge=0)
    voltage_min_v: float | None = Field(default=None, gt=0)
    voltage_max_v: float | None = Field(default=None, gt=0)
    payload_capacity_kg: float | None = Field(default=None, ge=0)
    grip_capacity_kg: float | None = Field(default=None, ge=0)
    max_supported_mass_kg: float | None = Field(default=None, ge=0)
    energy_wh: float | None = Field(default=None, ge=0)
    power_capacity_w: float | None = Field(default=None, ge=0)
    lift_extension_m: float | None = Field(default=None, ge=0)
    interfaces: list[str]
    requires_interfaces: list[str]
    provides: list[str]

    @model_validator(mode="after")
    def validate_voltage(self):
        if self.voltage_v == 0:
            if self.voltage_min_v is None or self.voltage_max_v is None:
                raise ValueError("Adapter voltage range is required when voltage_v is 0")
            if self.voltage_min_v > self.voltage_max_v:
                raise ValueError("Voltage range minimum exceeds maximum")
        return self


def validated_module(properties: dict) -> dict:
    try:
        return ModuleManifest.model_validate(properties).model_dump(exclude_none=True)
    except ValidationError as exc:
        module_id = properties.get("id", "<missing>")
        raise DataIntegrityError(f"Invalid Relate Module manifest {module_id}: {exc.error_count()} field error(s)") from exc
