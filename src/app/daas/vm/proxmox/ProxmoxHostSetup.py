"""One-time setup of the Proxmox host: the iso and image storages and the network bridges."""

from app.daas.ports.hypervisor import Reply
from app.daas.vm.proxmox.ProxmoxApi import ProxmoxApiConfig
from app.daas.vm.proxmox.ProxmoxRestRequest import ProxmoxRestRequest
from app.qweb.logging.logging import LogTarget, Loggable


class ProxmoxHostSetup(Loggable):
    """Creates the storages and bridges the DaaS backend needs on the Proxmox node.

    This is host provisioning, not part of the Hypervisor port that runs machines.
    """

    def __init__(self, rest: ProxmoxRestRequest, config: ProxmoxApiConfig):
        Loggable.__init__(self, LogTarget.VM)
        self.rest = rest
        self.config = config

    async def configure_services(self):
        """
        Configures proxmox initially (Storage+Network)
        """

        ret_iso = await self.configure_storage_iso()
        ret_img = await self.configure_storage_img()

        ret_brg = await self.configure_network()

        if ret_iso == 0 and ret_img == 0 and ret_brg == 0:
            return 0
        return 1

    async def configure_storage_iso(self) -> int:
        """
        Configures proxmox iso storage
        """
        check_iso, _ = await self.storage_status(
            self.config.node, self.config.storage_iso
        )
        self._log_info(f"Configure storage 'iso': {check_iso.status}")
        if check_iso is None:
            return 1
        if check_iso.status == 200:
            return 0
        self._log_info(f"Create storage 'iso': {check_iso.status}")
        ret_iso, _ = await self.create_storage(
            self.config.node,
            storage_name=self.config.storage_iso,
            storage_type="dir",
            storage_path=f"/home/{self.config.storage_iso}",
            storage_content="iso",
        )
        if ret_iso is not None and ret_iso.status == 200:
            return 0
        return 1

    async def configure_storage_img(self) -> int:
        """
        Configures proxmox image storage
        """
        check_iso, _ = await self.storage_status(
            self.config.node, self.config.storage_img
        )
        self._log_info(f"Configure storage 'img': {check_iso.status}")
        if check_iso is None:
            return 1
        if check_iso.status == 200:
            return 0
        self._log_info(f"Create storage 'img': {check_iso.status}")
        ret_iso, _ = await self.create_storage(
            self.config.node,
            storage_name=self.config.storage_img,
            storage_type="dir",
            storage_path=f"/home/{self.config.storage_img}",
            storage_content="images",
        )
        if ret_iso is not None and ret_iso.status == 200:
            return 0
        return 1

    async def configure_network(self) -> int:
        """
        Configures proxmox network
        """
        check_br0, _ = await self.network_status(self.config.node, "vmbr0")
        if check_br0.status != 200:
            self._log_info(f"vmbr0 {self.config.bridge_cidr_daas}")
            await self.revert_vmbr0(self.config.node)
            if self.config.bridge_adapter_daas != "":
                self._log_debug("Unset adapter IP")
                adapter, adapter_data = await self.set_network_adapter(
                    self.config.node,
                    net_name=f"{self.config.bridge_adapter_daas}",
                    net_type="eth",
                    net_cidr="0.0.0.0/32",
                    net_autostart=True,
                )
                self._log_debug(f"ADAPTER RESET: {adapter} -> {adapter_data}")
            br0, _ = await self.create_network(
                self.config.node,
                net_name=f"{self.config.bridge_name_daas}",
                net_type="bridge",
                net_cidr=f"{self.config.bridge_cidr_daas}",
                gateway=f"{self.config.bridge_gw_daas}",
                net_autostart=True,
                bridge_ports=f"{self.config.bridge_adapter_daas}",
            )
        else:
            br0 = True
        check_br1, _ = await self.network_status(self.config.node, "vmbr1")
        if check_br1.status != 200:
            self._log_info(f"vmbr1 {self.config.bridge_cidr_inst}")
            br1, _ = await self.create_network(
                self.config.node,
                net_name=self.config.bridge_name_inst,
                net_type="bridge",
                net_cidr=f"{self.config.bridge_cidr_inst}",
                net_autostart=True,
            )
        else:
            br1 = True
        check_br8, _ = await self.network_status(self.config.node, "vmbr8")
        if check_br8.status != 200:
            self._log_info(f"vmbr8 {self.config.bridge_cidr_ceph}")
            br8, _ = await self.create_network(
                self.config.node,
                net_name=f"{self.config.bridge_name_ceph}",
                net_type="bridge",
                net_cidr=f"{self.config.bridge_cidr_ceph}",
                net_autostart=True,
            )
        else:
            br8 = True
        check_br9, _ = await self.network_status(self.config.node, "vmbr9")
        if check_br9.status != 200:
            self._log_info(f"vmbr9 {self.config.bridge_cidr_cluster}")
            br9, _ = await self.create_network(
                self.config.node,
                net_name=f"{self.config.bridge_name_cluster}",
                net_type="bridge",
                net_cidr=f"{self.config.bridge_cidr_cluster}",
                net_autostart=True,
            )
        else:
            br9 = True
        if br0 is None or br1 is None or br8 is None or br9 is None:
            self._log_error("One or more bridges were not created!")
            return 1
        self._log_info("Bridges ready")
        return 0

    async def storage_status(
        self,
        vmnode: str,
        name: str,
    ) -> Reply:
        """
        Retrieves the status of a specified storage
        """
        url = f"nodes/{vmnode}/storage/{name}/status"
        result = await self.rest.session_request_async(
            "get", url, params={}, data={}, files={}
        )
        return result

    async def create_storage(
        self,
        vmnode: str,
        *,
        storage_name: str,
        storage_type: str,
        storage_path: str,
        storage_content: str,
    ) -> Reply:
        """
        Creates new storage folder on the specified node
        """
        obj = {
            "storage": storage_name,
            "type": storage_type,
            "path": storage_path,
            "content": storage_content,
        }
        result = await self.rest.session_request_sync(
            "post", vmnode, "storage", params={}, data=obj, files={}
        )
        return result

    async def network_status(self, vmnode: str, iface: str) -> Reply:
        """
        Retrieves netwoprk status for specific interface
        """
        url = f"nodes/{vmnode}/network/{iface}"
        result = await self.rest.session_request_async(
            "get", url, params={}, data={}, files={}
        )
        return result

    async def create_network(
        self,
        vmnode: str,
        *,
        net_name: str,
        net_type: str,
        net_cidr: str,
        net_autostart: bool,
        bridge_ports: str = "",
        gateway: str = "",
    ) -> Reply:
        """
        Creates new network device specified node
        """
        obj = {
            "iface": net_name,
            "type": net_type,
            "cidr": net_cidr,
            "bridge_ports": bridge_ports,
            "autostart": net_autostart,
        }
        if gateway != "":
            obj["gateway"] = gateway

        url = f"nodes/{vmnode}/network"
        result = await self.rest.session_request_sync(
            "post", vmnode, url, params={}, data=obj, files={}
        )
        result = await self.rest.session_request_sync(
            "put", vmnode, url, params={}, data={}, files={}
        )
        return result

    async def set_network_adapter(
        self,
        vmnode: str,
        *,
        net_name: str,
        net_type: str,
        net_cidr: str,
        net_autostart: bool,
        gateway: str = "",
    ) -> Reply:
        """
        Creates new network device specified node
        """
        obj = {
            "iface": net_name,
            "type": net_type,
            "cidr": net_cidr,
            "autostart": net_autostart,
        }
        if gateway != "":
            obj["gateway"] = gateway

        url = f"nodes/{vmnode}/network/{net_name}"
        result = await self.rest.session_request_sync(
            "put", vmnode, url, params={}, data=obj, files={}
        )
        return result

    async def revert_vmbr0(self, vmnode: str) -> Reply:
        """
        Reverts network vmbr0 configuration
        """
        url = f"nodes/{vmnode}/network/vmbr0"
        result = await self.rest.session_request_async(
            "delete", url, params={}, data={}, files={}
        )
        return result
