"""Port: the hypervisor that runs the virtual machines."""

from dataclasses import dataclass
from typing import Optional, Protocol, runtime_checkable


@dataclass(frozen=True)
class HypervisorResponse:
    """Outcome of a request to the hypervisor: an HTTP-like status and its reason.

    It replaces the aiohttp response object, so no HTTP library type reaches
    the callers.
    """

    status: int
    reason: str = ""


# Every operation answers with (response, data). The response is None when the
# operation could not be carried out at all; data is the payload of the answer.
Reply = tuple[Optional[HypervisorResponse], dict]


@runtime_checkable
class Hypervisor(Protocol):
    """Creates, runs and snapshots virtual machines on one node.

    `vmnode` is the node the machine lives on; `vmid` the id of the machine.
    """

    @property
    def node(self) -> str:
        """The node the machines run on"""

    @property
    def host_ip(self) -> str:
        """The address of the host that runs the hypervisor"""

    @property
    def iso_folder(self) -> str:
        """The folder of the installation images (ISO) on the host"""

    @property
    def image_folder(self) -> str:
        """The folder of the disk images of the machines on the host"""

    @property
    def connected(self) -> bool:
        """The hypervisor answered at the last start"""

    async def start(self) -> bool:
        """Connect, prepare the host (storages, networks) and test the connection; True when
        the hypervisor can be used"""

    async def stop(self) -> bool:
        """Disconnect"""

    def vm_address(self, vmid: int) -> str:
        """The address a machine gets on the instance network"""

    async def list_vms(self, vmnode: str) -> Reply:
        """All machines of the node"""

    async def start_vm(self, vmnode: str, vmid: int) -> Reply:
        """Start a machine and wait until the task is done"""

    async def stop_vm(self, vmnode: str, vmid: int) -> Reply:
        """Stop a machine and wait until the task is done"""

    async def suspend_vm(self, vmnode: str, vmid: int) -> Reply:
        """Suspend a machine"""

    async def resume_vm(self, vmnode: str, vmid: int) -> Reply:
        """Resume a suspended machine"""

    async def restart_vm(self, vmnode: str, vmid: int) -> Reply:
        """Stop and start a machine"""

    async def vm_status(self, vmnode: str, vmid: int) -> Reply:
        """Current status of a machine"""

    async def create_vm(
        self,
        vmnode: str,
        vmid: int,
        name: str,
        ostype: str,
        cores: int,
        memsize: int,
        disksize: int,
        ceph_pool: bool,
        iso_installer: str,
        keyboard_layout: str,
    ) -> Reply:
        """Create a machine that boots the installer iso"""

    async def clone_vm(
        self, vmnode: str, vmid: int, newid: int, snapname: str = ""
    ) -> Reply:
        """Clone a machine, optionally from a snapshot"""

    async def delete_vm(self, vmnode: str, vmid: int) -> Reply:
        """Delete a machine; data holds the exit status of the task"""

    async def get_vm_config(self, vmnode: str, vmid: int) -> Reply:
        """The configuration of a machine"""

    async def configure_vm_for_install(
        self,
        vmnode: str,
        vmid: int,
        name: str,
        ostype: str,
        cores: int,
        memsize: int,
        disksize: int,
        ceph_pool: bool,
        iso_installer: str,
        keyboard_layout: str,
    ) -> Reply:
        """Apply the installation configuration to a machine"""

    async def configure_vm_as_baseimage(
        self, vmnode: str, vmid: int, name: str, keyboard_layout: str
    ) -> Reply:
        """Apply the base image configuration to a machine after the installation"""

    async def list_snapshots(self, vmnode: str, vmid: int) -> Reply:
        """The snapshots of a machine"""

    async def create_snapshot(
        self, vmnode: str, vmid: int, snapname: str, desc: str
    ) -> Reply:
        """Create a snapshot including the memory state"""

    async def rollback_snapshot(self, vmnode: str, vmid: int, snapname: str) -> Reply:
        """Restore a snapshot"""

    async def convert_to_template(self, vmnode: str, vmid: int, disk: str) -> Reply:
        """Turn a base image into a template that can be cloned"""

    async def start_vnc(self, vmnode: str, vmid: int, password: str) -> Reply:
        """Open the vnc console of a machine with the given password"""
