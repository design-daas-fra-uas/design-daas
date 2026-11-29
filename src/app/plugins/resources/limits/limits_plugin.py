"""Resource limit plugin"""

from app.daas.common.enums import ConfigFile, ConfigSections
from app.daas.resources.limits.ressource_limits import (
    RETIRED_LIMIT_KEYS,
    RessourceLimitsConfig,
)
from app.plugins.resources.limits.limits_backend import LimitBackend
from app.plugins.resources.limits.limits_layer import LimitObjectLayer
from app.plugins.resources.limits.limits_tasks import (
    LimitTask,
    limit_get,
    limit_list,
    limit_put,
    limit_remove,
)
from app.qweb.common.config import config_from_section
from app.qweb.service.service_plugin import LoadOrder, PluginBase
from app.plugins.resources.limits.limits_routes import handler


class LimitPlugin(PluginBase):
    """Resource limit plugin"""

    def __init__(self):
        cfgfile_db = self.read_toml_file(ConfigFile.LIMITS)
        self.cfg_limit = config_from_section(
            RessourceLimitsConfig,
            cfgfile_db.get(ConfigSections.LIMITS.value, {}),
            retired=RETIRED_LIMIT_KEYS,
        )
        self.backend = LimitBackend(self.cfg_limit)
        self.objlayer = LimitObjectLayer(name=self.backend.name, backend=self.backend)
        self.systasks = []
        self.apitasks = [
            (LimitTask.LIMIT_GET.value, limit_get),
            (LimitTask.LIMIT_PUT.value, limit_put),
            (LimitTask.LIMIT_REMOVE.value, limit_remove),
            (LimitTask.LIMIT_LIST.value, limit_list),
        ]
        self.handlers = [handler]
        super().__init__(
            LoadOrder.Late,
            backends=[self.backend],
            layers=[self.objlayer],
            handlers=self.handlers,
            systasks=self.systasks,
            apitasks=self.apitasks,
        )
