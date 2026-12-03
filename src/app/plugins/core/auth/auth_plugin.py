"""Auth plugin"""

from app.daas.auth.auth_daas_remote import DaasRemoteAuthenticator
from app.daas.common.enums import ConfigFile, ConfigSections
from app.qweb.common.config import auth_config_from_section
from app.qweb.service.service_plugin import LoadOrder, PluginBase
from app.qweb.service.service_runtime import get_qweb_runtime
from app.plugins.core.auth.auth_backend import AuthBackend
from app.plugins.core.auth.auth_routes import handler
from app.plugins.core.auth.auth_tasks import AuthTask, whoami


class AuthPlugin(PluginBase):
    """Authplugin"""

    def __init__(
        self,
    ):
        cfgfile_auth = self.read_toml_file(ConfigFile.AUTH)
        self.cfg = auth_config_from_section(cfgfile_auth[ConfigSections.AUTH.value])
        self.backend = AuthBackend(self.cfg)
        self.obj_layer = []
        self.systasks = []
        self.apitasks = [(AuthTask.WHOAMI.value, whoami)]
        self.handlers = [handler]
        super().__init__(
            LoadOrder.Core,
            backends=[self.backend],
            layers=self.obj_layer,
            handlers=self.handlers,
            systasks=self.systasks,
            apitasks=self.apitasks,
            authenticator=self.backend.auth,
        )

    async def plugin_start(self) -> bool:
        """Connects the backend and sends the route list to the auth service"""
        result = await super().plugin_start()
        # All plugins are registered before the first one starts, so the
        # runtime knows every route here
        if isinstance(self.backend.auth, DaasRemoteAuthenticator):
            routes = list(get_qweb_runtime().blueprints.values())
            self.backend.auth.start_endpoint_sync(routes)
        return result
