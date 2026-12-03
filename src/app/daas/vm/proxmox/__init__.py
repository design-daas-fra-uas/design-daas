"""The Proxmox adapter of the Hypervisor port. The rest of the app does not import this package:
`app.daas.vm.create_hypervisor("proxmox", sections)` builds it from the sections of vm.toml.
"""

from typing import Any

from app.daas.adapter.adapter_http import HttpAdapterConfig
from app.daas.vm.proxmox.ProxmoxApi import ApiProxmox, ProxmoxApiConfig
from app.daas.vm.proxmox.ProxmoxRestRequest import ProxmoxRestConfig


def create(sections: dict[str, Any]) -> ApiProxmox:
    """The Proxmox hypervisor from vm.toml: [vm_api], [vm_rest] and [vm_http]; every key has a
    default, and the connection accepts the self-signed certificate of Proxmox unless the
    file says otherwise"""
    return ApiProxmox(
        ProxmoxApiConfig(**sections.get("vm_api", {})),
        ProxmoxRestConfig(**sections.get("vm_rest", {})),
        HttpAdapterConfig(**{"verify_tls": False, **sections.get("vm_http", {})}),
    )
