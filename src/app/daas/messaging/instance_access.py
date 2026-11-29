"""How the backend reaches its instances: ssh settings, the message queue, the channel.

The domain gets this from `get_services().instances`, so it does not look up the
messaging backend by name.
"""

from dataclasses import replace
from typing import Any

from app.daas.adapter.adapter_ssh import SshAdapter
from app.daas.messaging.instance_channel import AgentInstanceChannel, HubQueue


class InstanceAccess:
    """Wraps the messaging backend (its settings and the queue hub)"""

    def __init__(self, backend: Any):
        self._backend = backend

    @property
    def message_queue_enabled(self) -> bool:
        """Requests to the agents go through the message queue (else through ssh)"""
        return self._backend.cfg_main.enable_message_queue

    @property
    def online_test_method(self) -> str:
        """How to test that an instance is up: "queue" or "icmp" """
        return self._backend.cfg_main.test_method_online_state

    @property
    def log_ssh_results(self) -> bool:
        """Write the output of ssh commands into the log"""
        return self._backend.cfg_ssh.logresult

    def ssh_adapter(self, adr: str = "") -> SshAdapter:
        """Ssh adapter for the instance at adr; without adr the configured host"""
        cfg = self._backend.cfg_ssh
        if adr != "":
            cfg = replace(cfg, sshhost=adr)
        return SshAdapter(cfg)

    def channel(self) -> AgentInstanceChannel:
        """The channel to instances: ssh, plus the message queue when it is enabled"""
        return AgentInstanceChannel(
            self.ssh_adapter,
            HubQueue(self._backend.component),
            self.message_queue_enabled,
            self.log_ssh_results,
        )
