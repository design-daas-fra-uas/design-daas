# Changelog

All notable changes to this project are documented in this file. The project uses [Semantic
Versioning](https://semver.org/).

## [Unreleased]

- **Image forms fixed.** A create or clone whose image cannot be built now fails with the reason (it reported success and saved nothing); a failed build returns its log. On the Docker page the log of a failed build is shown, Image delete says that the object stays, Image inspect shows a summary before the full data, and object lists show the name first.
- **Container logs take the instance.** `/container/container_logs` expects `id_instance` instead of the object `id`, so the log of an environment can be read too. The form picks one of the running desktops.
- **Manage containers forms fixed.** The Environment field of Container start is used (it was ignored), "Kill process" decides how a desktop is stopped (it was always killed), Container stop offers the running desktops instead of asking for a typed instance ID, and `/container/container_list` says who started a desktop and when.
- **Cleanup estimate corrected.** The preview counts only space no other image shares (it added up full sizes: 19.1 GiB shown, 1.2 GiB freed), and the result counts images, not the hidden layers.
- **Cleanup of unused images (admins).** `/container/image_unused` lists images without a tag that no container uses, `/container/image_prune` removes them; the Images tab of the Docker page shows the list and asks first. Tagged images are never touched.
- **Docker page: row actions and confirmations.** `/container/container_list` names the instance of each desktop container; the running list has Stop and Logs buttons, and deleting an image or stopping a container asks first.
- **Standard permission groups.** `tools/permission_groups.py` creates endpoint groups such as "Manage containers" and "Manage VMs" in the auth service. It creates no rules.
- **Creating an object checks its real size.** The limit check of `baseimage_create` saw a container's KiB and a virtual machine's MiB and GiB as bytes, so any memory or disk passed. A start refused by a limit now answers "Resource limit reached" instead of "No instance".
- **Deleting your own admin account no longer wipes your data.** `/admin/delete_user_data` refuses the caller's own id, and the frontend hides the Delete button on your own admin page. Before, the data was deleted first and the auth service then refused to delete the account.
- **User limits are fixed and enforced.** A user without an own limit may have 1 VM, 1 container, 2 objects, 2 CPUs, 2 GiB memory and 10 GiB disk (`[limits] flb_*` still overrides). Admins are always unlimited, even with an own entry. Starting an existing object no longer counts it a second time, and an instance run by someone else no longer skips the check. The sample limit of owner 0 is no longer inserted at start (it showed up as "Deleted account #0"); delete an existing row once on the Limitation page.
- **Memory units fixed.** All sizes the app stores and compares are bytes (`app/daas/common/units.py` names the conversions at the edges: the container API takes KiB, the VM API takes MiB, Docker takes bytes, Proxmox takes MiB).
  - Containers were started with a memory cap 1024 times too large (4 GiB asked, 4 TiB given, so no desktop had a real limit). They now get the size of their object: the demo desktops `contx11` and `contwine` are capped at 4 GiB.
  - A container made from an app has 2 GiB of memory (the default was 2 MiB in KiB, hidden by the same factor).
  - A virtual machine stored its memory in MiB and the limit check counted it a million times too small; it is now stored in bytes and counted correctly (Proxmox still gets MiB; a VM stored in MiB by an older version is still read correctly).
  - A normal user's default memory share is half of the host (was a quarter, 3.6 GiB here, less than the 4 GiB of the demo desktops, so they could not be started).
- **The app no longer imports Proxmox (C2).** `app.daas.vm.create_hypervisor(kind, sections)` builds the hypervisor named by `[vm] type` in `vm.toml` (default `proxmox`) from the sections of the file, and the plugin and the rest of the app only know the `Hypervisor` port. A test checks that no file outside a hypervisor package imports one. The port gained `iso_folder`, `image_folder`, `connected`, `start()` and `stop()` (connect, make the storages and bridges, test the connection), so the VM backend and the host info no longer read Proxmox settings; the MAC prefix that Proxmox and dnsmasq share is in `app/daas/common/network.py`. Without a hypervisor the host info simply leaves out the ISO and image folders. Adding libvirt means adding a package `app/daas/vm/libvirt/` with a `create(sections)` function.
- Added `tools/bench.py` (baseline latency and throughput; numbers in `tools/bench-baseline.json`), the route `GET/POST /whoami` (the logged-in user; needs a login, no permission), and `.github/workflows/ci.yml` (runs `tools/check.py`). The 4 property tests of the Guacamole parser run in `tools/check.py` when `pytest` and `hypothesis` are installed (both are dev dependencies now). The HTTP adapter keeps one connection pool and one TLS context instead of making them for every call. Measured: checking the login costs about 7 ms per request and does not limit throughput, so there is no session cache.
- An agent whose broker login is refused three times in a row (the user was removed, or the switches were turned off again) uses the broker's default login until the login changes, instead of retrying it forever. `installer/rabbit/vm-logins-checklist.md` is the step-by-step test for VM logins; `installer/rabbit/broker_state.py` prints the broker's users, connections and queues.
- **Broker logins for virtual machines (A1), off by default.** With `[broker] vm_logins = true` a VM gets a login of its own like a container: the backend writes it into `/root/daas/broker.env` (Windows: `C:/Users/root/daas/broker.env`) over ssh in the post-boot task, and the agent in the VM reads that file (it waits 15 s for it at start, then uses `guest`, and switches by itself when the file appears later). With `remove_guest = true` the backend uses an account of its own (`daas-backend`) and removes the broker's default login `guest`. Both need VM images with the new agent (`make iso-reinstall`); an older agent ignores them. Not run on a real VM yet: only the container part and the broker side were checked on the live system.
- `tools/smoke.py --keep` leaves the started instance running. The 30-second broker check also declares the exchanges `replies` and `heartbeat`. A1 was checked live: a new container desktop connects as `inst-…` with one consumer on its own queue, and a request sent to that queue is answered through the `replies` exchange.
- **Broker isolation for container instances (A1).** Every container instance now has a RabbitMQ login of its own: it can read only its own queue (a name nobody else knows), publish only replies and heartbeats, and declare nothing. The backend makes the login through the broker's management API when it starts the container and removes it when the container stops; the login and queue name are derived from a secret key (`src/data/secrets/broker.key`) and the container name, so nothing is stored. The agent gets them as environment variables (`DAAS_BROKER_*`); without them (older images, VMs) it uses `guest` as before. The broker image is now `rabbitmq:3.13-management` with the API on `127.0.0.1:15672`. `make isolation` in `installer/rabbit/` tries to break the isolation on a throwaway broker (16 checks pass). Replies of agents with a login go through a new exchange `replies`, because the default exchange would let them write into any queue. **Rebuild the container images and the broker image after updating (see installer/rabbit/README.md); virtual machines are not covered yet.**
- Fixed the installer after the config cleanup: `daas-configure` read the Proxmox account from `apiuser` in `vm.toml` and `service_container.py` read `[sys] data_path` from `qweb.toml`; both keys now have defaults in the code, so the scripts use `daas@pve` and `data` when the files do not set them.
- The viewer page is no longer handed to the frontend as HTML. `GET /viewer/template/<id>` (same permission and owner check as before) now answers with `response_url`: the address of `GET /viewer/page/<ticket>`, a page that is served once for a random ticket valid for 60 seconds. The browser loads that address in an iframe of its own, so the page that holds the connection token no longer passes through the app and does not need to share its origin. CORS also accepts the origin `null` (the sandboxed page). `tools/smoke.py` follows the ticket and checks that it works once. The test page `/debug` (`enable_testing` only) still sets the old address and does not show the viewer any more.
- Stopping a VM or container now ends the running tasks of the object first (before, they were cancelled after the stop, so a clone or install could still touch a stopped VM). A task never cancels itself when it runs the stop. Tests: `test_stop_tasks.py`.
- `vm.toml` is down to `node` and `host_number`: the host address and the four bridge addresses derive from the number, every other Proxmox and HTTP key has a default, and explicit addresses of older files still win. The installer writes `public_url` to `local/qweb.toml` and no longer writes `local/proxy.toml`.
- Removed three routes that only answered `501 not implemented` and had no callers: `POST /inst/vminvoke_filesystem`,
  `POST /inst/vminvoke_rtt` and `POST /node/vminvoke_upload`. `docs/api.md` now lists 126 routes.
- Removed dead code: `cfg_installers_deploy`, `cfg_installers_execute` and `create_rpc_task`.
- Added named constructors for the JSON response envelope (`ok`, `bad_request`, `forbidden`, `not_found`,
  `server_error`, `failed` in `app/daas/common/results.py`) and used them for 224 `QwebResult(...)` calls. The JSON the
  routes return is unchanged; a syntax-tree comparison of all 22 changed files and unit tests check this.
- Added `CommandResult` (code, stdout, stderr) as the return type of `ssh_call`, `scp_upload_call` and the instance
  invoke methods. It is a named tuple, so existing `code, out, err = ...` code keeps working.
- **Fixed:** the host network setup of a VM (dnsmasq and six iptables rules, nine ssh calls) ran its blocking `ssh` calls
  directly on the event loop, which also serves the desktop streams, so every user's stream stalled while a VM started
  (0.6 s with 0.1 s per call in a test; seconds with real ssh). The calls now run on worker threads. The same fix was
  applied to the printer setup in `proxy_extensions.py`.
- Added the first port, `HostNetwork` (`app/daas/ports/host_network.py`). `NodeController` is its ssh adapter and its methods
  are now `assign_address` and `allow_forwarding` (were `node_vmconfigure_dhcp` and `node_vmconfigure_iptables`; the routes
  `/node/vmconfigure_dhcp` and `/node/vmconfigure_iptables` are unchanged). Tests check the exact host commands and that the
  event loop is not blocked.
- **Fixed:** `DockerRequest` called the blocking docker SDK directly inside `async` methods, so an image build (minutes), a
  container stop or kill (seconds, polled every 0.1 s until the container is gone), `inspect`, `logs` and `info` froze
  the event loop that also serves the desktop streams. All SDK calls now run on worker threads; operations on the same
  container name or image tag are serialized by a lock, so they cannot race (before, the blocked loop did that by accident).
- Added the `ContainerRuntime` port (`app/daas/ports/container_runtime.py`); `DockerRequest` is its docker adapter. The
  methods have runtime-neutral names (`build_image`, `list_images`, `delete_image`, `inspect_image`, `start_container`,
  `stop_container`, `list_containers`, `container_logs`, `container_state`, `container_ip`, `daemon_info`) and return
  `CommandResult`. `container_state` replaces `docker_container_get`, which handed docker SDK objects to the callers. The
  routes and their names are unchanged.
- `DockerRequest` split: the translation of container settings into docker options (`docker_config.py`, pure functions, no
  global state) and the mapping of SDK objects to info objects (`docker_mapping.py`) moved out; the class shrank from
  554 to about 330 lines.
- Added the `InstanceChannel` port (`app/daas/ports/instance_channel.py`) and its adapter `AgentInstanceChannel`
  (`app/daas/messaging/instance_channel.py`): the code that reaches the agent of an instance over ssh/scp or the RabbitMQ
  request/response moved out of `base_instance.py` (283 to 198 lines), takes its dependencies as arguments and has tests for the exact
  command lines, rpc requests and messages. The protected methods the other instance classes call are unchanged.
- Removed a check that could never be true: the Windows queue path tested `is_online(...) is None`, but `is_online` returns a bool; the
  offline case was and is answered by `call_rpc` ("msg request failed").
- Added the `Hypervisor` port (`app/daas/ports/hypervisor.py`); `ApiProxmox` is its Proxmox adapter. The methods have
  hypervisor-neutral names (`start_vm`, `stop_vm`, `list_vms`, `create_vm`, `clone_vm`, `delete_vm`, `get_vm_config`,
  `configure_vm_for_install`, `configure_vm_as_baseimage`, `list_snapshots`, `create_snapshot`, `rollback_snapshot`,
  `convert_to_template`, `start_vnc`, plus `suspend_vm`, `resume_vm`, `restart_vm`, `vm_status`). Answers carry a
  `HypervisorResponse` (status, reason) instead of an aiohttp response, so no HTTP library type reaches the callers.
- Split `ApiProxmox` (742 to 391 lines): the one-time setup of storages and bridges moved to `ProxmoxHostSetup`, which the VM
  backend runs at start. Removed the unused wrappers `prox_storage_list`, `prox_storage_delete`, `prox_upload_iso` and
  `prox_network_revert`. A fake Proxmox server in the tests pins down the exact requests (paths, methods, bodies, session
  headers, task polling, the `qm set --args` call).
- `tools/smoke.py --check-vm` also calls `/vm/list` (read-only) to check the hypervisor.
- Added the `AuthClient` port (`app/daas/ports/auth_client.py`) with three questions: who is behind a login token (`session`), may
  this user call this endpoint (`permission`) and which endpoints exist (`sync_endpoints`). `DaasRemoteAuthenticator` did all of
  it in one 324-line class; it is now 170 lines of decisions on top of an injected client. `HttpAuthClient` is the adapter for the
  Java auth service (own service login, renewal a minute before it ends, one retry when the service rejects it) and
  `CachingAuthClient` is a wrapper that reuses allow/deny answers for 30 seconds and never caches errors. Requests and decisions are
  unchanged; 33 tests against a fake auth service pin them down, including the exact login form and headers.
- Added `Services` (`app/daas/services.py`): the domain now asks for a port (`get_services().hypervisor`, `.containers`,
  `.host_network`) instead of looking a concrete adapter up by name and type (`get_backend_component(BackendName.VM, ApiProxmox)`).
  `main.py` builds the services once the backends are started; a service that is not configured raises `ServiceUnavailable` where it
  is used; tests replace services with `set_services(...)`. 48 lookups in 16 files were moved (VM, container, node); the callers
  read `hypervisor.node`, `.host_ip` and `.vm_address(vmid)` instead of the Proxmox config. A first test runs the system status code
  against a fake container runtime.
- Database seam: `await get_services().database()` returns the connected database facade, and `services.py` is the only
  place that imports the `Database` class. 70 lookups `await get_database(Database)` in 26 files use it, so 69 function-level
  imports of `Database` (a workaround for the import cycle between the objects and the database facade) are gone;
  `get_database` was removed from `qweb_tools`, which no longer imports a domain class. Tests can give a fake database with
  `Services(database=factory)`; a domain function (`create_response_url_start`) is now tested that way.
- Import cycles removed: function-level `app` imports went from 100 to 4 and `pylint` finds no cyclic imports. The four left are
  deliberate: the composition root `services.py` (it imports the internal service classes and `Database` so the code that uses
  them does not) and `runtime_access.py`. How: the shared proxy types moved to `proxy_types.py`; `RessourceLimits` and `Systeminfo`
  are served by `Services` (`get_services().limits` / `.info`, 12 lookups); the instance class checks `is_machine` by name instead of
  importing the object class; the web framework asks `runtime_access.current_runtime()` (forwarding to the same
  `get_qweb_runtime`) instead of importing the runtime module; `blueprint_handler_base` imports `QwebProcessorContexts` from its
  real module; the task argument types need no run-time imports.
- Layering rules (`tools/layers.py`, checked by a unit test and by `tools/check.py`): every module belongs to a layer
  (kernel, ports, core, adapters, web, framework, plugins) and may only import from the layers below it. The 50 imports that
  already broke a rule are the baseline (`tools/layers-baseline.json`); a new violation fails the check, a fixed one shrinks the
  baseline. The kernel and the ports have none.
- Shared kernel `app/kernel`: `Loggable`/`LogTarget`, the request id and the result envelope (`QwebResult`, `ok()`,
  `bad_request()`, `CommandResult`, ...) moved there from the web framework and from `daas/common`, so the domain no longer imports
  the framework for them (77 imports). `Loggable` no longer needs the runtime: the traceback of an error log follows
  `set_error_traces(...)`, which the runtime sets at start. The old module paths still re-export the moved names.
- `tools/check.py` runs every offline check in one command: format, lint, import, unit tests, layering, smoke self-test.
- Tests for the object lifecycle (`app/daas/objects/test_object_lifecycle.py`, 41 tests) against in-memory fakes of the database and
  the ports (`app/daas/testing/fakes.py`): start, stop, delete and the limits check for containers and VMs, environments, target
  configuration, the clone argument check. Ten deliberate breakages of the code were all caught. Three differences between
  container and machine objects are pinned on purpose (marked DIFFERENCE).
- Ten methods that container and machine objects had word for word (`env_get`, `envs_get`, `env_stop`, `_get_inst_by_env`,
  `_phase_clone_check_args`, `environment_finalize/delete/get`, `environments_get`, `__repr__`) are written once, in
  `SharedObjectMixin` (`objects/shared.py`) and `ObjectApiMixin`; each object class keeps a one-line `__repr__` that points at the
  shared one (a dataclass would replace an inherited one).
- The configuration steps of container and machine objects (`configure_applist/tasklist/target`, `execute_tasks`, `execute_task`) are written once in `objects/config_shared.py`; the differences that exist stay as per-class settings. A failed task is now logged for containers too.
- `start` and `stop` of container and machine objects are written once (`DaasBaseObject`); a container or VM only says how to start and stop its workload (`_start_workload`, `_stop_workload`).
- Container and machine objects are one class each (`objects/object_container.py`, `objects/object_machine.py`) instead of a chain of four classes in four files each; eight files removed. `choose_template_root` moved to `object_machine.py`.
- Database filters are typed (`db/db_filter.py`) and use bound parameters; no SQL is built from strings any more. A value that is not a number no longer raises a database error on an integer column, it matches nothing.
- Routes are declared with `api_route(...)`, which fills in what nearly all of them share; the route files are about a third shorter (3093 to 2104 lines) and all 139 routes have exactly the same settings as before. `@logged_task` replaces the logging line at the start of 108 task functions.
- The domain gets every backend through `get_services()` (files, ceph, proxy, extensions, tasks, instances, database manager, settings); no more lookups by backend name (97 to 0) and no direct runtime reads outside plugins and framework. The services are built in `app/daas/composition.py`.
- `auth.toml` is smaller (19 keys to 7, every key has a default): the local login mode is gone (every request is checked with the auth service), and the switches `enable_auth_user`, `enable_auth_token`, `enable_auth_endpoint` and `enable_entity_verification` are gone (always on). The four log flags are one, `enable_logging`; results of auth requests are never logged (they hold tokens). `enable_verify_tls` now defaults to `true`. An older `config/local/auth.toml` with the retired keys still loads. **Behaviour change:** endpoint permissions are now always enforced (they were off when `DAAS_AUTH_CHECK_ENDPOINTS` was `false`). The installer no longer knows `DAAS_AUTH_MODE` and `DAAS_AUTH_CHECK_ENDPOINTS`.
- Config: `extensions.toml`, `files.toml` and `info.toml` are gone and their values are defaults in the code (`ProxyExtensionsConfig`, `FilestoreConfig.under(data_path)`, `SysteminfoConfig`); the folders of the file store are `<data>/tmp`, `shared`, `upload`, `docker`, `endpoint_info` as before. `container.toml` lost `[container_request]` (`host` and `logrequest` were never used); `db.toml` lost `[samples]` and `data_path`/`enable_echo` (defaults), and a missing key now uses the default. The list of properties hidden from API answers is one constant, `EXCLUDED_OBJECT_PROPERTIES` (the unused copy in `base_object.py` is gone), and `known_daas_images` is built from the service containers plus the desktop images. Old `config/local/container.toml` files with `[container_request] host` still load; the installer no longer writes that file.
- Config, second round (offline checks done, **not restarted or smoke-tested yet**): limits come from the server (system limit = its CPUs, memory and disk; a user without an own limit gets 2 VMs, 5 images, 10 objects and a quarter of the CPUs and memory, a tenth of the disk; admins have no limit of their own, asked with `GET /admin/<id>` of the auth service and cached); `limits.toml` is gone and only overrides are read. `logging.toml` holds 5 keys (`log_targets` replaces 26 switches, old switches still load). `qweb.toml`, `proxy.toml`, `messaging.toml` and `node.toml` are defaults in code: one `public_url` replaces the two copies of the viewer address, CORS defaults to the pages of that host, debugging and echo default to off. `vm.toml` is NOT changed yet.
- `tools/smoke.py --check-system` also calls `/monitoring/get_system_status` (read-only, admin).
- Added `tools/metrics.py` (refactor metrics with a saved baseline) and `tools/smoke.py` (smoke test of the core user
  path against a running system, with a `--selftest` mode).

## [2.0.0]

- **Breaking — database:** one PostgreSQL 18 (`daas-0-postgres`, `installer/postgres`, `127.0.0.1:5432`) replaces
  both MariaDB servers. It holds `mergedb` (DaaS backend, `db_type = "postgres"`, driver psycopg) and
  `design_backend` (auth service, own user without access to `mergedb`). The auth service no longer has its own
  database container and runs on the host network. Existing data was copied over and compared row by row; the
  MariaDB data folder `src/data/db/mariadb` is left as it was.
- `POST /admin/delete_user_data` (admin only): stops a user's tasks and instances and deletes their objects with
  their environments, files, apps and resource limit. The frontend calls it before deleting the account and keeps
  the account if anything could not be deleted (`400` with the list).
- Endpoint permission check (`enable_auth_endpoint = true`): admins are let through without asking the auth service,
  and its allow/deny answers are reused for 30 seconds (`PERMISSION_CACHE_SECONDS`), so a changed rule takes effect
  after at most that long.

- **Breaking — new installer:** `make env` → `make install` → `make status` replaces the old targets and `HOST_*`
  variables. All settings are in `installer/daas.env`; every component has `make <component>-{install,start,stop,
  restart,status,logs,delete,reinstall}`, a `check.bash` and a README, and logs go to `/var/log/daas-installer.log`.
- **Breaking — config:** passwords and host values are no longer in git. The installer writes them to
  `src/config/local/*.toml` (git-ignored), which is merged over the tracked files; tracked files are never edited.
  Every key is now required, unused keys were removed, and the SSH and MAC-prefix settings exist in one place only.
- **Breaking — defaults:** remote auth (Java service on `:8080`), MariaDB instead of SQLite, backend on `127.0.0.1`,
  `debug` and test routes off.
- **Breaking — routes are data:** each route has a `name`, `url` and `description` and is handled by
  `handle_request(name)`.
- Added the Java auth service install (own MariaDB, backup, admin password script) and the frontend as a container
  behind nginx.
- Added API docs generated from the routes: `GET /api/docs`, `/api/docs.json` and `make -C src api-docs`
  (`docs/api.md`).
- Added the `X-Request-ID` header: it is in every log line, in the response, and passed on to the auth service.
- Added `/monitoring/get_quota` (user limits vs. current usage) and `/monitoring/get_system_status` (admins: backend,
  auth service, service containers, frontend). `make status` also shows the auth service health.
- Added role checks (`admin_only`, `protect_system_objects`), MariaDB connect retries, printer setup in instances and a
  boot progress log.
- Updated guacd to 1.6.0, the wine image to Debian trixie / Wine 10, one Windows ISO script for 10 and 11, and
  rewrote the Proxmox, nginx/TLS and ISO setup to be re-runnable.
- Reworked RabbitMQ messaging: one connection per thread, reconnect without running a command twice, clean stop.
- Less duplicated code: create/clone tasks share one flow, VM and container objects share one API class, plugins no
  longer repeat their setup.
- Better logs: warnings vs. errors used correctly, real tracebacks, service and container names in errors, every
  closed connection logged with its reason, no `print()` in the instance agent.
- Python packages pinned to the tested versions.
- Fixed: routes that need a login ran their task before the login and owner check (e.g. `/vm/delete` with a bad token
  already deleted the VM, `/vm/start` created instances for user `-1`).
- Fixed: expired tokens were never refreshed (now `401` instead of `403`), and `bearer` in a JSON body was ignored.
- Fixed: admin monitoring and admin task routes found nothing because the owner id was a string.
- Fixed: unchecked checkboxes counted as checked, and missing optional arguments caused `500` errors.
- Fixed: missing objects answer `404`, ownership failures `403`, unimplemented routes `501` instead of `500`.
- Fixed: the Guacamole tunnel leaked closed connections and counted its stats wrong; the microphone and printer proxies
  did not stop when one side closed.
- Fixed: the auth adapter crashed when the auth service was down and dropped the admin role with endpoint checks on.
- Fixed: the instance agent died on an unknown request type, and its runner never stopped cleanly.
- Fixed: broken node and test routes, task launch and task error handling, installers uploaded twice, clone skipping
  the limit check, `du`/`df` blocking the backend, and 22 mutable default arguments.
- Removed the old extensions `Backend/` and `webapp/`, the audio servers, `src/Dockerfile`, the test and plot scripts,
  the SQLite migration script, the guacamole-client submodule and the old start/stop scripts.
- Removed dead and commented-out code, unused config keys, static files and the `pandas`, `matplotlib`,
  `nest_asyncio` and `mypy` dependencies.
- Removed real credentials from the config files.
