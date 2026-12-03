"""The hypervisors that can run the virtual machines.

Each one is a package in this folder with a function `create(sections)` that builds an adapter of
the `Hypervisor` port from the sections of vm.toml. The app asks for one by name (`[vm] type`,
default "proxmox") and never imports a package of a hypervisor itself, so another one (libvirt, ...)
can be added by adding a package.
"""

import importlib
from typing import Any

from app.daas.ports.hypervisor import Hypervisor

DEFAULT_TYPE = "proxmox"


class UnknownHypervisor(ValueError):
    """vm.toml names a hypervisor that does not exist"""


def create_hypervisor(kind: str, sections: dict[str, Any]) -> Hypervisor:
    """The adapter of the hypervisor `kind`, made from the sections of vm.toml"""
    if not kind.isidentifier():
        raise UnknownHypervisor(f"Not a hypervisor name: {kind!r}")
    try:
        module = importlib.import_module(f"app.daas.vm.{kind}")
    except ModuleNotFoundError as exe:
        if exe.name != f"app.daas.vm.{kind}":
            raise
        raise UnknownHypervisor(
            f"No hypervisor called {kind!r} (vm.toml [vm] type)"
        ) from exe
    return module.create(sections)
