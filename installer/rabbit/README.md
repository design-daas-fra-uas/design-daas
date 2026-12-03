# rabbit: message broker

RabbitMQ, the message broker between the **DaaS backend** and the **DaaS
agent** inside every instance (container instances and VMs). The backend
sends requests (start an app, set the resolution, mount a folder, ...)
through it and gets the answers back; the agents send heartbeats through it
so the backend knows which instances are alive.

## What is in the image

The official `rabbitmq:3.13-management` image (the last 3.x release, with the management API)
plus `rabbitmq.conf` with one setting:

- `heartbeat = 3`: broker and clients check each other every 3 seconds
  (RabbitMQ default: 60), so a dead instance agent is noticed after ~6s.

Everything else is the image default: user `guest` / password `guest`,
which the official image allows from any address. Virtual machines (and
container images from before the instance logins) still use it; the
backend uses it for its own connection and for the management API.

## Instance logins (container instances)

Every **container instance** has a login of its own, made by the backend
when it starts the container and removed when it stops
(`app/daas/messaging/instance_broker.py`):

- user `inst-<hash>`, a password and a queue `q.<hash>`, all derived from a
  secret key (`src/data/secrets/broker.key`, made at the first start, root
  only) and the container name, so nothing is stored in the database.
- The login may **read only its own queue**, **publish only to the
  `replies` and `heartbeat` exchanges**, and declare nothing. It has no
  management tag. So a compromised desktop cannot read the requests of
  another desktop, and cannot send requests to one (the default exchange,
  which reaches every queue by name, is not allowed to it).
- The agent gets the login as the environment variables `DAAS_BROKER_USER`,
  `DAAS_BROKER_PASSWORD` and `DAAS_BROKER_QUEUE` of the container. An agent
  without them (older images, virtual machines) uses `guest` and the queue
  named after its address, as before.
- The broker keeps no data, so a restart of the broker container forgets the
  logins. The backend checks every 30 seconds (`[broker] reconcile_seconds`
  in `messaging.toml`) that each running instance has its login and queue
  again, and removes the logins of instances that are gone.
- The management API (15672) is published on `127.0.0.1` of the host only.
- The same check declares the exchanges `replies` and `heartbeat`, because an instance login
  may not declare them and a restarted broker has none until the backend does.
- **Desktops that were running before the update** still run the old agent (guest login, queue
  named after the address). The backend sends their requests to the new queue, which they do not
  read, so commands to them fail until the desktop is stopped and started again.

`make isolation` (in `installer/rabbit/`, as root) starts a throwaway broker
and tries to break this: read another queue, publish to it, declare things,
use the management API. It prints one line per attempt.

### Virtual machines and removing `guest`

Step by step, with the checks and the rollback: [vm-logins-checklist.md](vm-logins-checklist.md).
`broker_state.py` (as root) prints the broker's users, connections and queues.

A virtual machine cannot be given environment variables, so the backend writes its login into a
file next to the agent's code (`/root/daas/broker.env` on Linux, `C:/Users/root/daas/broker.env` on
Windows) over ssh, in the post-boot task, as soon as the machine answers
(`app/daas/tasks/broker_login.py`). The agent connects with the default login `guest` if it has
none after 15 seconds, and switches to its own login as soon as the file appears. The file holds
the password and is written readable for its owner only.

This needs **VM images with the agent of this version** (the agent code is copied into the image
when it is built): rebuild them with `make iso-reinstall` in `installer/`, or copy
`src/app/daas/messaging` into `/root/daas/` of an existing base machine. An older agent ignores
the file and the queue of its login, so a machine with an old agent would not answer requests.
That is why both switches below are **off by default**. In `config/local/messaging.toml`:

```toml
[broker]
vm_logins = true      # step 1: machines get logins (every VM image has the new agent)
remove_guest = true   # step 2: take `guest` away (no agent uses it any more)
```

With `remove_guest` the backend signs in with an account of its own (`daas-backend`, derived from
the secret key like the instance logins) and removes `guest` at every check, because a restarted
broker has `guest` again. Do not switch it on while a container desktop of an old image or a VM
with an old agent is still running: it would lose its connection.

## How it is used

- Container **`daas-0-rabbit`** from image **`daas-0-rabbit`**.
- The **DaaS backend starts it** on its own start and stops it on its stop
  (`[service_containers]` in `src/config/container.toml`), with 2 CPUs and
  2 GiB memory.
- Port `5672` (AMQP, what the backend and the agents use), bound to
  `172.17.0.1` (the docker0 bridge address), so only the host and the
  containers reach it, not the network outside. (`4369`, epmd for
  RabbitMQ clustering, is not published: DaaS runs a single broker.)
- The agents connect to `172.17.0.1:5672` (`rabbit_ip` in
  `src/app/daas/messaging/runner_instance.py`), the backend too
  (`rabbitmq_host` in `src/config/messaging.toml`).
- Each VM agent consumes a queue named after its IP (e.g. `192.168.223.50`),
  the backend sends RPC requests there. A container agent consumes the queue
  of its login.
- No volume: queues and messages are not kept when the container stops.
  That is fine, all of them are short-lived.

## Commands

From `installer/` (normal use):

```bash
make rabbit-install     # build the image; a running daas-0-rabbit is restarted from it
make rabbit-status      # running / stopped / not installed
make rabbit-logs        # follow the broker log
make rabbit-restart     # restart the container (agents and backend reconnect)
make rabbit-stop | rabbit-start
make rabbit-reinstall   # delete + build + start
make rabbit-delete      # stop it and remove the image
```

Restarting the broker drops every connection for a few seconds; the agents
and the backend reconnect by themselves.

From `installer/rabbit/` (working on the image itself), as root:

| Command | What it does |
|---|---|
| `make build` | Builds `daas-0-rabbit`. A running container keeps the old image until it is restarted |
| `make check` | Starts a test container `daas-0-rabbit-test` without published ports (does not clash with the running broker), checks it is up, `heartbeat = 3`, the `guest` login from other hosts and that port 5672 speaks AMQP. Removes it again |
| `make clean` | Removes the image |

Look inside the running broker:

```bash
docker exec daas-0-rabbit rabbitmqctl list_queues name messages consumers
docker exec daas-0-rabbit rabbitmqctl list_connections user peer_host state
```

## Things to know

- **Security**: `guest`/`guest` with access from every address. That is
  acceptable only because the ports are bound to `172.17.0.1`; never
  publish them on a public address.
- The backend opens a new AMQP connection for every RPC call to an
  instance (`hub_backend.py`), about 5 per second on a running system.
  It works, but fills the broker log with connect/close lines.

## Files

| File | Content |
|---|---|
| `Dockerfile` | `rabbitmq:3.13` + `rabbitmq.conf` |
| `rabbitmq.conf` | `heartbeat = 3` |
| `check.bash` | Smoke test behind `make check` |
| `Makefile` | build, check, clean |
