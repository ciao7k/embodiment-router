"""Initial graph catalog. It is inserted with ON CREATE, preserving later user edits."""

CAPABILITIES = {
    "mobility": "Move through the warehouse",
    "vision": "See shelves and obstacles",
    "elevated_vision": "Raise the camera",
    "grasp": "Grip and carry an item",
    "obstacle_detection": "Detect nearby obstacles",
    "compute": "Control the robot",
    "power": "Supply electrical power",
}

INTERFACES = ["mount", "control", "usb", "grip_mount", "lift_mount"]

MODULES = [
    dict(id="base_compact", label="Compact mobile base", kind="mobile_base", cost=280, mass_kg=8.0,
         height_m=0.55, power_w=35, voltage_v=12, interfaces=["mount", "grip_mount", "lift_mount"],
         requires_interfaces=[], requires_kinds=["controller", "battery"], payload_capacity_kg=5.0,
         provides=["mobility"]),
    dict(id="base_heavy", label="Heavy mobile base", kind="mobile_base", cost=420, mass_kg=14.0,
         height_m=0.72, power_w=55, voltage_v=24, interfaces=["mount", "grip_mount", "lift_mount"],
         requires_interfaces=[], requires_kinds=["controller", "battery"], payload_capacity_kg=12.0,
         provides=["mobility"]),
    dict(id="camera_usb", label="USB camera with adapter", kind="camera", cost=90, mass_kg=0.3,
         height_m=0.08, power_w=5, voltage_v=0, interfaces=[], requires_interfaces=["usb", "mount"],
         requires_kinds=["controller", "mobile_base"], provides=["vision"]),
    dict(id="camera_stereo", label="Stereo camera with adapter", kind="camera", cost=170, mass_kg=0.6,
         height_m=0.1, power_w=12, voltage_v=0, interfaces=[], requires_interfaces=["usb", "mount"],
         requires_kinds=["controller", "mobile_base"], provides=["vision"]),
    dict(id="lift_12v", label="Camera lift 12 V", kind="camera_lift", cost=160, mass_kg=1.2,
         height_m=0.08, power_w=28, voltage_v=12, interfaces=["mount"],
         requires_interfaces=["lift_mount", "control"], requires_kinds=["mobile_base", "camera", "controller"],
         lift_extension_m=0.85, max_supported_mass_kg=1.0, provides=["elevated_vision"]),
    dict(id="lift_24v", label="Camera lift 24 V", kind="camera_lift", cost=190, mass_kg=1.5,
         height_m=0.1, power_w=36, voltage_v=24, interfaces=["mount"],
         requires_interfaces=["lift_mount", "control"], requires_kinds=["mobile_base", "camera", "controller"],
         lift_extension_m=0.9, max_supported_mass_kg=1.5, provides=["elevated_vision"]),
    dict(id="gripper_light", label="Light gripper", kind="gripper", cost=120, mass_kg=0.8,
         height_m=0.05, power_w=18, voltage_v=12, interfaces=[], requires_interfaces=["grip_mount", "control"],
         requires_kinds=["mobile_base", "controller"], grip_capacity_kg=2.0, provides=["grasp"]),
    dict(id="gripper_heavy", label="Heavy gripper", kind="gripper", cost=210, mass_kg=1.8,
         height_m=0.07, power_w=32, voltage_v=24, interfaces=[], requires_interfaces=["grip_mount", "control"],
         requires_kinds=["mobile_base", "controller"], grip_capacity_kg=6.0, provides=["grasp"]),
    dict(id="sensor_ir", label="IR obstacle sensor with adapter", kind="obstacle_sensor", cost=45, mass_kg=0.2,
         height_m=0.04, power_w=3, voltage_v=0, interfaces=[], requires_interfaces=["control", "mount"],
         requires_kinds=["controller", "mobile_base"], provides=["obstacle_detection"]),
    dict(id="battery_12v", label="12 V battery", kind="battery", cost=110, mass_kg=2.0,
         height_m=0.08, power_w=0, voltage_v=12, power_capacity_w=100, energy_wh=180, interfaces=[],
         requires_interfaces=[], requires_kinds=[], provides=["power"]),
    dict(id="battery_24v", label="24 V battery", kind="battery", cost=160, mass_kg=3.2,
         height_m=0.1, power_w=0, voltage_v=24, power_capacity_w=180, energy_wh=360, interfaces=[],
         requires_interfaces=[], requires_kinds=[], provides=["power"]),
    dict(id="controller_basic", label="Robot controller with regulator", kind="controller", cost=100, mass_kg=0.7,
         height_m=0.08, power_w=12, voltage_v=0, interfaces=["control", "usb"],
         requires_interfaces=[], requires_kinds=["battery"], provides=["compute"]),
]

TASKS = [
    dict(id="shelf_inspection", label="Inspect high shelves", description="Move to a high shelf and inspect it with a raised camera.",
         required_capabilities=["mobility", "vision", "elevated_vision"], min_camera_height_m=1.3,
         goal_distance_m=4.0, default_budget=900),
    dict(id="carry_item", label="Carry an item", description="Pick up a 3 kg item and move it to the destination.",
         required_capabilities=["mobility", "grasp"], payload_kg=3.0,
         goal_distance_m=3.0, default_budget=1000),
    dict(id="low_passage", label="Pass through low passage", description="Travel through a 0.7 m high passage.",
         required_capabilities=["mobility"], max_height_m=0.7,
         goal_distance_m=5.0, default_budget=600),
]

for _module in MODULES:
    _module["available"] = True
    if _module["voltage_v"] == 0:
        _module["voltage_min_v"] = 12
        _module["voltage_max_v"] = 24

CONFLICTS = [("base_compact", "gripper_heavy")]

MODULE_REQUIREMENTS = {
    "mobile_base": ["compute", "power", "obstacle_detection"],
    "camera": ["compute", "mobility"],
    "camera_lift": ["vision", "compute", "mobility"],
    "gripper": ["compute", "mobility"],
    "obstacle_sensor": ["compute", "mobility"],
    "battery": [],
    "controller": ["power"],
}
