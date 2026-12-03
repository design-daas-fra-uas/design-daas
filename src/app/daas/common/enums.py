from enum import Enum


class BackendName(Enum):
    EXTENSIONS = "extensions"
    DB = "db"
    TASK = "task"
    PROXY = "proxy"
    MESSAGING = "messaging"
    INFO = "info"
    ADMIN = "admin"
    AUTH = "auth"
    NODE = "node"
    LIMITS = "limits"
    FILE = "file"
    CEPH = "ceph"
    CONTAINER = "container"
    VM = "vm"
    PHASES = "phases"
    INSTANCES = "instances"
    TESTING = "testbackend"


class LayerName(Enum):
    DB = "db"
    LIMIT = "limits"
    TASK = "task"
    TESTING = "testing"


class ConfigFile(Enum):
    CONTAINER = "container.toml"
    PROXY = "proxy.toml"
    VM = "vm.toml"
    CEPH = "ceph.toml"
    DB = "db.toml"
    NODE = "node.toml"
    AUTH = "auth.toml"
    LIMITS = "limits.toml"
    LOG = "logging.toml"
    MESSAGING = "messaging.toml"


class ConfigSections(Enum):
    PROXY_VIEWER = "viewer"
    MESSAGING = "instances"
    MESSAGING_QUEUE = "inst_queue"
    MESSAGING_SSH = "inst_ssh"
    MESSAGING_BROKER = "broker"
    LIMITS = "limits"
    DB = "db"
    LOG = "log"
    AUTH = "auth"
    AUTH_REMOTE = "remote"
    HOST_DNS = "host_dns"
    HOST_SSH = "host_ssh"
    VM_API = "vm_api"
    VM_REST = "vm_rest"
    VM_HTTP = "vm_http"
    CONTAINER_REQUEST = "container_request"
    CONTAINER_SERVICES = "service_containers"
    CEPH_STORE = "cephstore"
    CEPH_DAASFS = "cephstore.daasfs"
