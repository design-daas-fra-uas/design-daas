# Checklist: broker logins for virtual machines

Do this once the VM images have the agent of this version. Nothing here changes the running
system until step 3: `vm_logins` and `remove_guest` are off by default.

Commands with `#` in front of them run as root (`su -`), the others as `daas`.
The management API is read with `curl -u guest:guest http://127.0.0.1:15672/api/...`
(works as `daas`, on this host only) until step 6.

## 1. Update the agent in the VM images

For each image (debian12, win10, win11) one of:

- **New image:** `make iso-reinstall` in `installer/`, then create the base machine again.
- **Existing base machine:** copy the new agent into it and restart the agent. The agent folder
  in the machine is `/root/daas/` (Windows: `C:/Users/root/daas/`):

  ```bash
  scp -r /daas/design-daas/src/app/daas/messaging/. root@<vm-ip>:/root/daas/
  ssh root@<vm-ip> 'pkill -f daas.runner_instance; cd /root && nohup python3 -m daas.runner_instance >/dev/null 2>&1 &'
  ```

  On Windows copy the same files to `C:/Users/root/daas/` and restart the machine.

Check that `qmsg/common/qmsg_login.py` is in the machine under the agent folder.

## 2. Check that the old way still works (no change yet)

1. Start a VM from the dashboard. Wait until it is online.
2. `tail -f /daas/design-daas/src/data/logs/debug.log | grep -a qmsg` shows
   `Client online: 192.168.223.<n>` within about 20 seconds of the boot (a new agent waits up to
   15 seconds for a login before it uses `guest`).
3. Start an app in it. The answer comes back (`Answer from ... exit code 0`).

If this fails, the agent copy is wrong: fix it before going on.

## 3. Switch the VM logins on

```bash
# cat >> /daas/design-daas/src/config/local/messaging.toml <<'EOF'
[broker]
vm_logins = true
EOF
# systemctl restart daas.service && sleep 30 && systemctl is-active daas.service
# systemctl show daas.service -p NRestarts        # expect 0
```

(If the file exists already, add the `vm_logins = true` line under its `[broker]` table.)

## 4. Check a VM

1. Stop the VM from step 2 if it still runs, and start it again.
2. The log shows `Broker login delivered to 192.168.223.<n>` (post-boot task).
   - Not there after a few minutes: the ssh upload failed. Look for
     `Delivering the broker login ... failed` or `did not take its broker login`.
   - **Windows:** check that the file exists: `ssh root@<vm-ip> "dir C:\Users\root\daas\broker.env"`.
     If the upload path is wrong for scp on Windows, tell me what `scp` printed.
3. The management API shows the machine's own login on its own queue:

   ```bash
   curl -s -u guest:guest http://127.0.0.1:15672/api/connections | python3 -c "
   import sys,json
   for c in json.load(sys.stdin): print(c['user'], c['peer_host'])"
   ```

   Expect lines `inst-… 192.168.223.<n>` (two: heartbeats and requests) and no `guest` for that
   address.
4. Start an app in the VM: the answer comes back through the queue.
5. Stop the VM: its `inst-…` user and `q.…` queue disappear from `/api/users` and `/api/queues`.
6. Do steps 1 to 5 for a Linux and for each Windows image.

## 5. Check the isolation from the VM (optional)

From a shell in the VM, with the VM's own login file (`/root/daas/broker.env`):

```bash
python3 - <<'EOF'
import pika
env = dict(l.strip().split("=", 1) for l in open("/root/daas/broker.env"))
params = pika.ConnectionParameters("172.17.0.1", credentials=pika.PlainCredentials(
    env["DAAS_BROKER_USER"], env["DAAS_BROKER_PASSWORD"]))
ch = pika.BlockingConnection(params).channel()
try:
    ch.queue_declare("some-other-queue")
    print("BAD: it may declare queues")
except pika.exceptions.ChannelClosedByBroker as exe:
    print("ok:", exe)
EOF
```

## 6. Take `guest` away

Only when **no** old agent is running: no desktop of an old container image, no VM with the old
agent (stop and start them all first).

```bash
# cat >> /daas/design-daas/src/config/local/messaging.toml <<'EOF'
remove_guest = true
EOF
# systemctl restart daas.service && sleep 40 && systemctl is-active daas.service
```

Check:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -u guest:guest http://127.0.0.1:15672/api/overview   # 401
python3 /daas/design-daas/tools/smoke.py ... --keep      # 10/10, as before
```

and a VM and a container desktop start and answer requests as in step 4.

The backend now signs in as `daas-backend`. To look at the broker after this, as root, run
`/daas/design-daas/installer/rabbit/broker_state.py` (it reads the backend's account from the
secret key file and prints the users, connections and queues).

## Rollback

Remove the lines from `config/local/messaging.toml` and restart the backend:

```bash
# sed -i '/^vm_logins/d;/^remove_guest/d' /daas/design-daas/src/config/local/messaging.toml
# systemctl restart daas.service
```

The broker is recreated at the restart, so `guest` is back. A machine whose agent still finds its
login file tries that login, is refused three times, and then uses `guest` like an old agent
(about 15 seconds). Stop and start the machine once, so the backend sends to the queue named after
its address again.
