"""VM plugin"""

from app.daas.common.enums import ConfigFile
from app.daas.vm import DEFAULT_TYPE, create_hypervisor
from app.plugins.platform.vm.vm_backend import VmBackend
from app.plugins.platform.vm.vm_tasks import (
    VMTask,
    vmclone,
    vmconfig_get,
    vmconfig_set_post_install,
    vmconfig_set_pre_install,
    vmcreate,
    vmdelete,
    vmlist,
    vmsnapshot_create,
    vmsnapshot_list,
    vmsnapshot_rollback,
    vmstart,
    vmstatus,
    vmstop,
    vmtemplate_convert,
)
from app.qweb.service.service_plugin import LoadOrder, PluginBase
from app.plugins.platform.vm.vm_routes import handler


class VmPlugin(PluginBase):
    """VM plugin"""

    def __init__(
        self,
    ):
        cfgfile_db = self.read_toml_file(ConfigFile.VM)
        hypervisor = create_hypervisor(
            cfgfile_db.get("vm", {}).get("type", DEFAULT_TYPE), cfgfile_db
        )
        self.backend = VmBackend(hypervisor)
        self.systasks = []
        self.apitasks = [
            (VMTask.VM_LIST.value, vmlist),
            (VMTask.VM_STATUS.value, vmstatus),
            (VMTask.VM_CONFIG_GET.value, vmconfig_get),
            (VMTask.VM_CONFIG_SET_PRE.value, vmconfig_set_pre_install),
            (VMTask.VM_CONFIG_SET_POST.value, vmconfig_set_post_install),
            (VMTask.VM_SNAPSHOT_LIST.value, vmsnapshot_list),
            (VMTask.VM_SNAPSHOT_CREATE.value, vmsnapshot_create),
            (VMTask.VM_SNAPSHOT_ROLLBACK.value, vmsnapshot_rollback),
            (VMTask.VM_TEMPLATE_CONVERT.value, vmtemplate_convert),
            (VMTask.VM_START.value, vmstart),
            (VMTask.VM_STOP.value, vmstop),
            (VMTask.VM_DELETE.value, vmdelete),
            (VMTask.VM_CREATE.value, vmcreate),
            (VMTask.VM_CLONE.value, vmclone),
        ]
        self.handlers = [handler]
        super().__init__(
            LoadOrder.Platform,
            backends=[self.backend],
            handlers=self.handlers,
            apitasks=self.apitasks,
            systasks=self.systasks,
        )
