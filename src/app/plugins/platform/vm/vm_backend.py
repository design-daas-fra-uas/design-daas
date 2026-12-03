"""VM Backend"""

from app.daas.common.enums import BackendName
from app.daas.ports.hypervisor import Hypervisor
from app.qweb.service.service_context import QwebBackend


class VmBackend(QwebBackend):
    """VM backend: runs whatever hypervisor vm.toml names"""

    component: Hypervisor

    def __init__(self, hypervisor: Hypervisor):
        self.component = hypervisor
        QwebBackend.__init__(self, name=BackendName.VM.value, component=self.component)

    async def connect(self) -> bool:
        """Connects adapter"""
        if self.component is not None:
            self.connected = await self.component.start()
            return self.connected
        return False

    async def disconnect(self) -> bool:
        """Disconnects adapter"""
        if self.component is not None:
            await self.component.stop()
            self.connected = self.component.connected
            return True
        return False
