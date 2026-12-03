# Backend configuration (`src/config`)

One TOML file per plugin area. The backend reads them once at startup
(`main.py` → plugin `__init__`), so restart `daas.service` after a change.

A file only has to hold what a site changes: a key that is missing uses the
default of the matching dataclass (see the header of each file). A key the
dataclass does not know stops the plugin from loading, so a typo is noticed.

Relative paths are resolved against `src/` (the working directory of the
backend), except `logging.toml log_dir` and the docker `-v` volumes in
`container.toml`, which are relative to `src/data/`.

| File | Read by | Purpose |
|---|---|---|
| `qweb.toml` | runtime (`ConfigReader`) | HTTP server, TLS, CORS, folders |
| `logging.toml` | runtime (`LoggerConfig`) | log files and log targets |
| `auth.toml` | `AuthPlugin` | where the auth service is, how the backend logs in to it |
| `db.toml` | `DatabasePlugin` | postgres / sqlite connection, sample data on or off |
| `container.toml` | `ContainerPlugin` | the service containers started by the backend |
| `vm.toml` | `VmPlugin` | Proxmox API, node, storages, network bridges |
| `node.toml` | `NodePlugin` | dnsmasq DHCP entries, local SSH |
| `messaging.toml` | `MessagingPlugin` / `InstancePlugin` | RabbitMQ + SSH to instances |
| `ceph.toml` | `CephPlugin` | CephFS mounts (disabled by default) |

## Local overrides: `config/local/` (not in git)

Every file is read together with `config/local/<same name>.toml` when that
exists (`app/qweb/common/tomlfile.py`): its keys replace the ones here,
tables are merged key by key. The folder is ignored by git and readable
by root only.

The tracked files here hold **generic defaults** and empty password
placeholders. Everything that depends on the host, and every password, is
written to `config/local/` by `installer/daas/configure.bash`
(`make daas-configure`) from `installer/daas.env`. The installer never
edits the tracked files, so `git status` stays clean after an install.
Manual edits in `config/local/` are overwritten on the next
`make daas-configure`; change `installer/daas.env` instead.

| Override | Keys | From `installer/daas.env` |
|---|---|---|
| `local/qweb.toml` | `[sys] public_url` | `DAAS_PUBLIC_URL` (also the viewer address and the default CORS host) |
| `local/vm.toml` | `[vm_rest] apipass` | `PVE_API_PASSWORD` (Proxmox account `daas@pve`) |
| | `[vm_api] node`, `host_number` | `HOST_NAME`, `HOST_NUMBER` (the four bridge addresses `192.168.{123,223,100,200}.N/24` follow from it) |
| | `[vm_api] bridge_gw_daas`, `bridge_adapter_daas` | `192.168.123.1` / `NET_DEVICE`, empty when `STANDALONE` |
| `local/db.toml` | `[db] db_pass` | `DAAS_DB_PASSWORD` (PostgreSQL superuser) |
| `local/auth.toml` | `[auth.remote] url`, `clientid`, `scope`, `username`, `password` | `http://127.0.0.1:AUTH_PORT`, `OAUTH_CLIENT_ID`, `admin`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` |

Never put a password into a tracked file: this repository is public.

## Instance logins on the message broker

`messaging.toml` does not exist in git; a site can create `config/local/messaging.toml` with a
`[broker]` table (`BrokerConfig`, `app/daas/messaging/broker_admin.py`):

| Key | Default | Meaning |
|---|---|---|
| `per_instance_logins` | `true` | each container instance gets its own broker login, limited to its own queue. `false`: every agent uses the broker's default login (needed only until the container images are rebuilt) |
| `api_url` | `http://127.0.0.1:15672` | the broker's management API |
| `api_user`, `api_password` | `guest` | its account |
| `vm_logins` | `false` | virtual machines get logins too (the backend writes the login into the machine over ssh). Switch on when every VM image has the agent of this version |
| `remove_guest` | `false` | removes the broker's default login; the backend signs in with an account of its own. Switch on when no agent uses `guest` any more |
| `reconcile_seconds` | `30` | how often the backend checks that every instance still has its login |

## Values to change for production

`enable_testing` and `debug` are `false`: the test routes (`/testing`, `/baseline0`..`6`,
some without login) are not loaded. Set it to `true` only on a test system.


| File | Key | Now | Why |
|---|---|---|---|
| `qweb.toml` | `allow_origin` | `"*"` | any web site may call the API from a browser |
| `db.toml` | `include_samples` | `true` | sample objects created on every start |

Keys that no code read were removed on 2026-11-06. Before adding a key here,
add the field to its dataclass and read it somewhere.
