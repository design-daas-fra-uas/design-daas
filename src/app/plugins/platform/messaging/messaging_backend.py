"""Messaging Backend"""

import asyncio
from typing import Optional

from app.daas.adapter.adapter_ssh import SshAdapterConfig
from app.daas.common.config import InstanceControllerConfig
from app.daas.common.enums import BackendName
from app.daas.messaging.broker_admin import BrokerAdmin, BrokerConfig
from app.daas.messaging.instance_broker import InstanceBroker
from app.daas.messaging.qmsg.hub_backend import QHubBackend, QHubConfigBackend
from app.daas.services import get_services
from app.qweb.service.service_context import QwebBackend


class MessagingBackend(QwebBackend):
    """Messaging backend"""

    cfg: QHubConfigBackend
    component: QHubBackend

    def __init__(
        self,
        cfg_main: InstanceControllerConfig,
        cfg_queue: QHubConfigBackend,
        cfg_ssh: SshAdapterConfig,
        cfg_broker: Optional[BrokerConfig] = None,
    ):
        self.cfg_main = cfg_main
        self.cfg_hub = cfg_queue
        self.cfg_ssh = cfg_ssh
        self.cfg_broker = cfg_broker or BrokerConfig()
        self.component = QHubBackend(self.cfg_hub)
        # One login per container instance; None: every agent uses the broker's default login
        self.broker: Optional[InstanceBroker] = None
        if self.cfg_broker.per_instance_logins:
            self.broker = InstanceBroker(
                BrokerAdmin(self.cfg_broker),
                lambda: f"{get_services().settings.data_root}/secrets/broker.key",
                self.component.bind_queue,
                self.component.unbind_queue,
                self.cfg_broker.vm_logins,
                self.cfg_broker.remove_guest,
            )
        self._reconcile_task: Optional[asyncio.Task] = None
        QwebBackend.__init__(
            self, name=BackendName.MESSAGING.value, component=self.component
        )

    async def connect(self) -> bool:
        """Connects adapter"""
        if self.component is not None:
            if self.broker is not None:
                # With `remove_guest` the backend signs in with an account of its own; the
                # check below makes it (the hub connects as soon as the account exists)
                user, password = self.broker.use_backend_account()
                if user:
                    self.component.set_credentials(user, password)
                if self._reconcile_task is None:
                    self._reconcile_task = asyncio.create_task(
                        self.broker.run(
                            self._running_instances, self.cfg_broker.reconcile_seconds
                        )
                    )
            await self.component.start()
            return True
        return False

    async def _running_instances(self) -> list[tuple[str, str]]:
        """(name of the login, address) of every instance in the database: containers, and
        virtual machines when they have logins too"""
        dbase = await get_services().database()
        running = []
        for inst in await dbase.all_instances():
            if not inst.host:
                continue
            if inst.container:
                running.append((inst.container, inst.host))
            elif self.cfg_broker.vm_logins:
                obj = await dbase.get_daas_object(inst.id_app)
                if obj is not None and obj.is_machine():
                    running.append((f"vm.{obj.id_proxmox}", inst.host))
        return running

    async def disconnect(self) -> bool:
        """Disconnects adapter"""
        if self._reconcile_task is not None:
            self._reconcile_task.cancel()
            self._reconcile_task = None
        if self.component is not None:
            await self.component.stop()
            self.connected = False
            return True
        return False
