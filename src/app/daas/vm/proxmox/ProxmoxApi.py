"""Proxmox adapter of the Hypervisor port (virtual machines on one node)."""

import asyncio
from dataclasses import dataclass
from app.daas.adapter.adapter_http import HttpAdapterConfig
from app.daas.common.network import MAC_PREFIX
from app.daas.ports.hypervisor import Reply
from app.daas.vm.proxmox.ProxmoxRestRequest import ProxmoxRestRequest, ProxmoxRestConfig
from app.daas.vm.proxmox.ProxmoxConfigStore import (
    ProxmoxConfigStore,
    ProxmoxConfigStoreConfig,
)
from app.kernel.logging import LogTarget, Loggable


@dataclass(kw_only=True)
class ProxmoxApiConfig:
    """
    Config for Proxmox. The addresses of the host come from one number (the last
    part of its address on every network): `host_number = 11` gives 192.168.123.11
    on the DaaS network, 192.168.223.11 on the instance network and so on. An
    address that is set explicitly wins, so older vm.toml files keep working.
    """

    node: str = "pve"
    host_number: int = 11
    hostIp: str = ""
    # Instance network (vmbr1); dnsmasq hands out these addresses
    prefixip: str = "192.168.223"
    prefixmac: str = MAC_PREFIX
    # Storages are folders under main_folder, created by the backend on startup
    main_folder: str = "/home"
    storage_iso: str = "daas-iso"
    storage_img: str = "daas-img"
    storage_ceph: str = "daas-ceph"
    # Bridges created on startup if missing. An empty adapter means no physical port;
    # only the DaaS bridge can have one, the others are internal.
    bridge_name_daas: str = "vmbr0"
    bridge_cidr_daas: str = ""
    bridge_gw_daas: str = ""
    bridge_adapter_daas: str = ""
    bridge_name_inst: str = "vmbr1"
    bridge_cidr_inst: str = ""
    bridge_name_ceph: str = "vmbr8"
    bridge_cidr_ceph: str = ""
    bridge_name_cluster: str = "vmbr9"
    bridge_cidr_cluster: str = ""

    def __post_init__(self):
        n = self.host_number
        self.hostIp = self.hostIp or f"192.168.123.{n}"
        self.bridge_cidr_daas = self.bridge_cidr_daas or f"192.168.123.{n}/24"
        self.bridge_cidr_inst = self.bridge_cidr_inst or f"{self.prefixip}.{n}/24"
        self.bridge_cidr_ceph = self.bridge_cidr_ceph or f"192.168.100.{n}/24"
        self.bridge_cidr_cluster = self.bridge_cidr_cluster or f"192.168.200.{n}/24"


# pylint: disable=too-many-arguments


class ApiProxmox(Loggable):
    """The Hypervisor port on top of the Proxmox REST api"""

    def __init__(
        self,
        cfg_api: ProxmoxApiConfig,
        cfg_rest: ProxmoxRestConfig,
        cfg_http: HttpAdapterConfig,
    ):
        Loggable.__init__(self, LogTarget.VM)
        self.config_prox = cfg_api
        self.connected = False
        self.config_prox_http = cfg_http
        self.rest = ProxmoxRestRequest(cfg_rest, cfg_http)
        cfg_store = ProxmoxConfigStoreConfig(
            storage_iso=self.config_prox.storage_iso,
            storage_img=self.config_prox.storage_img,
            storage_ceph=self.config_prox.storage_ceph,
            bridge_name_inst=self.config_prox.bridge_name_inst,
            prefixmac=self.config_prox.prefixmac,
        )
        self.config_store = ProxmoxConfigStore(cfg_store)

    @property
    def node(self) -> str:
        """The node the machines run on"""
        return self.config_prox.node

    @property
    def host_ip(self) -> str:
        """The address of the Proxmox host"""
        return self.config_prox.hostIp

    @property
    def iso_folder(self) -> str:
        """The folder of the installation images (ISO) on the host"""
        return f"{self.config_prox.main_folder}/{self.config_prox.storage_iso}"

    @property
    def image_folder(self) -> str:
        """The folder of the disk images of the machines on the host"""
        return f"{self.config_prox.main_folder}/{self.config_prox.storage_img}"

    async def start(self) -> bool:
        """Connects, makes the storages and bridges when they are missing, tests the connection"""
        # pylint: disable=import-outside-toplevel,cyclic-import
        from app.daas.vm.proxmox.ProxmoxHostSetup import ProxmoxHostSetup

        connected = await self.connect()
        await ProxmoxHostSetup(self.rest, self.config_prox).configure_services()
        await self.connection_test()
        return connected

    async def stop(self) -> bool:
        """Disconnects"""
        return await self.disconnect()

    def vm_address(self, vmid: int) -> str:
        """The address a machine gets on the instance network"""
        return f"{self.config_prox.prefixip}.{vmid}"

    async def connection_test(self):
        """
        Tests connection of utilized backend-services
        """
        result = True

        res_prox, _ = await self._connection_request()
        if res_prox is not None and res_prox.status != 200:
            self._log_error("Connection test failed: 'proxmox'")
            result = False
        else:
            self._log_info("Connection test successful: 'proxmox'")
        return result

    async def connect(self):
        """Connects the component"""
        response, data = await self._connection_request()
        if response.status != 200:
            self._log_error(f"Proxmox connection failed: {data}", 1)
            self.connected = False
        else:
            self.connected = True
        return self.connected

    async def disconnect(self) -> bool:
        """Disconnects the component"""
        self.docker = None
        self.connected = False
        return True

    async def start_vm(self, vmnode: str, vmid: int) -> Reply:
        """
        Starts the specified vm via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/status/start"
        return await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data={}, files={}
        )

    async def stop_vm(self, vmnode: str, vmid: int) -> Reply:
        """
        Stops the specified vm via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/status/stop"
        return await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data={}, files={}
        )

    async def suspend_vm(self, vmnode: str, vmid: int) -> Reply:
        """
        Suspends the vm and via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/status/suspend"
        return await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data={}, files={}
        )

    async def resume_vm(self, vmnode: str, vmid: int) -> Reply:
        """
        Resumes the vm and via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/status/resume"
        return await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data={}, files={}
        )

    async def restart_vm(self, vmnode: str, vmid: int) -> Reply:
        """
        Restarts the specified vm via proxmox api
        """
        result, data = await self.stop_vm(vmnode, vmid)
        if result is not None and result.status == 200:
            result, data = await self.start_vm(vmnode, vmid)
        return result, data

    async def vm_status(self, vmnode: str, vmid: int) -> Reply:
        """
        Returns status for the specified vm via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/status/current"
        return await self.rest.session_request_async(
            "get", url, params={}, data={}, files={}
        )

    async def list_vms(self, vmnode: str) -> Reply:
        """
        Lists all vms via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/"
        return await self.rest.session_request_async(
            "get", url, params={}, data={}, files={}
        )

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
        """
        Creates a new vm via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/"
        obj = self.config_store.create_vmconf_installation(
            vmid=vmid,
            name=name,
            ostype=ostype,
            cores=cores,
            memsize=memsize,
            disksize=disksize,
            ceph_pool=ceph_pool,
            iso_installer=iso_installer,
            keyboard_layout=keyboard_layout,
        )
        args = obj.pop("args", "")
        result, data = await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data=obj, files={}
        )
        if result is not None and result.status == 200 and args != "":
            if not await self.__set_args_as_root(vmid, args):
                return None, {}
        return result, data

    async def clone_vm(
        self,
        vmnode: str,
        vmid: int,
        newid: int,
        snapname: str = "",
    ) -> Reply:
        """
        Clones a vm via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/clone"
        data = {"newid": newid, "name": f"vm-{newid}"}
        if snapname != "":
            data["snapname"] = snapname

        return await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data=data, files={}
        )

    async def delete_vm(self, vmnode: str, vmid: int) -> Reply:
        """
        Deletes a vm via proxmox api and waits for the destroy task
        (the returned data holds its exitstatus)
        """
        url = f"nodes/{vmnode}/qemu/{vmid}"
        return await self.rest.session_request_sync(
            "delete", vmnode, url, params={}, data={}, files={}
        )

    async def get_vm_config(self, vmnode: str, vmid: int) -> Reply:
        """
        Retrieves a vm config via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/config"
        return await self.rest.session_request_async(
            "get", url, params={}, data={}, files={}
        )

    async def set_vm_config(self, vmnode: str, vmid: int, cfg: dict) -> Reply:
        """
        Posts new vm config to proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/config"
        cfg = dict(cfg)
        args = cfg.pop("args", "")
        result, data = await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data=cfg, files={}
        )
        if result is not None and result.status == 200 and args != "":
            if not await self.__set_args_as_root(vmid, args):
                return None, {}
        return result, data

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
        """
        Posts new vm config to proxmox api
        """
        cfg = self.config_store.create_vmconf_installation(
            vmid=vmid,
            name=name,
            ostype=ostype,
            cores=cores,
            memsize=memsize,
            disksize=disksize,
            ceph_pool=ceph_pool,
            iso_installer=iso_installer,
            keyboard_layout=keyboard_layout,
        )
        return await self.set_vm_config(vmnode, vmid, cfg)

    async def configure_vm_as_baseimage(
        self, vmnode: str, vmid: int, name: str, keyboard_layout: str
    ) -> Reply:
        """
        Posts new vm config to proxmox api
        """
        cfg = self.config_store.create_vmconf_baseimage(vmid, name, keyboard_layout)
        return await self.set_vm_config(vmnode, vmid, cfg)

    async def list_snapshots(self, vmnode: str, vmid: int) -> Reply:
        """
        Retrieves a list of all vm snapshots via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/snapshot"
        return await self.rest.session_request_async(
            "get", url, params={}, data={}, files={}
        )

    async def create_snapshot(
        self, vmnode: str, vmid: int, snapname: str, desc: str
    ) -> Reply:
        """
        Creates a new vm snapshot via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/snapshot"
        result = await self.rest.session_request_sync(
            "post",
            vmnode,
            url,
            params={},
            data={"snapname": snapname, "description": desc, "vmstate": 1},
            files={},
        )
        return result

    async def rollback_snapshot(self, vmnode: str, vmid: int, snapname: str) -> Reply:
        """
        Restores a vm snapshot via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/snapshot/{snapname}/rollback"
        result = await self.rest.session_request_sync(
            "post",
            vmnode,
            url,
            params={},
            data={"snapname": snapname},
            files={},
        )
        return result

    async def convert_to_template(self, vmnode: str, vmid: int, disk: str) -> Reply:
        """
        Converts a base image into a template via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/template"
        result = await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data={"disk": disk}, files={}
        )
        return result

    async def start_vnc(self, vmnode: str, vmid: int, password: str) -> Reply:
        """
        Starts vnc within the specified vm
        """
        result, data = await self._monitor(
            vmnode, vmid, f"set_password vnc {password} -d vnc2"
        )
        if result is not None and result.status == 200:
            result, data = await self._monitor(
                vmnode, vmid, "expire_password vnc never -d vnc2"
            )
        self._log_info(f"vnc configured for vm {vmid}")
        return result, data

    async def _monitor(self, vmnode: str, vmid: int, monitor: str) -> Reply:
        """
        Runs the specified monitor command via proxmox api
        """
        url = f"nodes/{vmnode}/qemu/{vmid}/monitor"
        return await self.rest.session_request_sync(
            "post", vmnode, url, {"command": monitor}, data={}, files={}
        )

    async def _connection_request(self) -> Reply:
        """
        Test to check if the service is available
        """
        url = "nodes/"
        return await self.rest.session_request_async(
            "get", url, params={}, data={}, files={}
        )

    async def __set_args_as_root(self, vmid: int, args: str) -> bool:
        """
        Sets the qemu 'args' of a vm with `qm set` on this host.
        Proxmox lets only root@pam set 'args', the api user may be another one.
        The backend runs as root and on the proxmox node (single node setup).
        """
        proc = await asyncio.create_subprocess_exec(
            "qm",
            "set",
            str(vmid),
            "--args",
            args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, err = await proc.communicate()
        if proc.returncode != 0:
            self._log_error(f"qm set args failed for {vmid}: {err.decode().strip()}")
            return False
        self._log_info(f"qm set args for {vmid}: {args}")
        return True
