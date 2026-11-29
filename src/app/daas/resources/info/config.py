from dataclasses import dataclass, field

# Hidden from API answers: credentials of the objects. Not a setting: a mistake in a file must
# not be able to leak them.
EXCLUDED_OBJECT_PROPERTIES = (
    "id_proxmox",
    "stateinfo",
    "os_password",
    "os_username",
    "vnc_username",
    "vnc_password",
    "vnc_port_instance",
    "vnc_port_system",
)

# Images that count as "DaaS" next to the service containers of container.toml
DESKTOP_IMAGES = ("x11vnc", "wine", "daas-frontend")

# The owner of everything that is shared (the system objects, templates)
SYSTEM_OBJECT_OWNER = 0


@dataclass(kw_only=True)
class SysteminfoConfig:
    """Config data for Systeminfo tool"""

    # Names of images and VMs that count as "DaaS" in the /monitoring and /admin listings
    known_daas_images: list = field(default_factory=lambda: list(DESKTOP_IMAGES))
    known_daas_vms: list = field(default_factory=list)
    excluded_object_properties: list = field(
        default_factory=lambda: list(EXCLUDED_OBJECT_PROPERTIES)
    )
    system_object_owner: int = SYSTEM_OBJECT_OWNER
