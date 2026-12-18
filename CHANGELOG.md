# Changelog

All notable changes to this project are documented in this file. The project uses [Semantic
Versioning](https://semver.org/).

## [2.1.0]

### Added

- Admins can remove unused images that have no tag (`/container/image_unused`, `/container/image_prune`)
- Docker page: Stop and Logs buttons, plus a confirmation before deleting or stopping
- Each container instance gets its own RabbitMQ login and queue. VMs can get one too with `[broker] vm_logins = true` (off by default and not yet tested on a real VM)
- `GET/POST /whoami` route
- CI workflow

### Changed

- The viewer now loads with a one-time ticket (`GET /viewer/page/<ticket>`)
- `/container/container_logs` takes `id_instance` instead of the object `id`
- Default user limits: 1 VM, 1 container, 2 objects, 2 CPUs, 2 GiB memory and 10 GiB disk. Admins have no limits
- Smaller config: most keys now have defaults in code, and `limits.toml`, `extensions.toml`, `files.toml` and `info.toml` are gone
- **Breaking:** endpoint permissions are always enforced
- **Upgrade:** rebuild the container images and the broker image (see `installer/rabbit/README.md`)
- Architecture: ports and adapters for hypervisor, containers, network, agent channel and auth. Proxmox is used only through its adapter, there are no import cycles, and layering rules are checked
- Container and VM objects share their code and are one class each
- Routes are declared with `api_route`, and database filters use bound parameters

### Fixed

- Failed image builds now report the reason and the build log instead of success
- Container start now uses the Environment field and the "Kill process" option
- The cleanup estimate showed too much freed space
- Memory units: containers got a limit 1024× too large, and the VM limit check was wrong
- The limit check now uses the real sizes, and starting an existing object no longer counts it twice
- Deleting your own admin account no longer wipes your data
- Blocking Docker and SSH calls no longer freeze the desktop streams
- Stopping a VM or container ends its running tasks first
- The installer works again after the config cleanup
- The agent stops retrying a broker login that keeps getting refused

### Removed

- Three routes that only answered `501`, and some dead code

## [2.0.0]

### Breaking

- One PostgreSQL 18 database replaces both MariaDB servers. Existing data was migrated
- New installer: `make env` → `make install` → `make status`, with all settings in `installer/daas.env`
- Passwords and host values are no longer in git. The installer writes them to `src/config/local/*.toml`
- New defaults: remote auth (Java service on `:8080`), backend on `127.0.0.1`, and debug and test routes off
- Routes are defined as data (`name`, `url`, `description`)

### Added

- `POST /admin/delete_user_data`: deletes all of a user's data before their account is deleted
- Installs for the Java auth service and the frontend (nginx container)
- API docs generated from the routes (`/api/docs`, `docs/api.md`)
- `X-Request-ID` header in logs and responses
- `/monitoring/get_quota` and `/monitoring/get_system_status`
- Role checks, database connect retries, printer setup in instances and a boot progress log

### Changed

- Permission answers are cached for 30 seconds, and admins skip the auth service check
- Updated guacd to 1.6.0 and Wine to 10, with one Windows ISO script for 10 and 11. The setup scripts can be run again safely
- Reworked RabbitMQ messaging: one connection per thread, safe reconnects and a clean stop
- Less duplicated code and better logs
- Python packages pinned to the tested versions

### Fixed

- Protected routes ran their task before the login check (e.g. `/vm/delete` with a bad token deleted the VM)
- Expired tokens were never refreshed
- Admin monitoring and task routes found nothing
- Correct status codes: `404`, `403` and `501` instead of `500`
- Connection leaks in the Guacamole tunnel and the microphone and printer proxies
- The auth adapter crashed when the auth service was down
- The instance agent crashed on unknown requests
- Various route, task, installer and limit-check bugs

### Removed

- Old extensions, audio servers, scripts and the guacamole-client submodule
- Dead code, unused config keys and unused dependencies
- Real credentials from the config files