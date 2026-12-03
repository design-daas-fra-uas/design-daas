#!/usr/bin/env python3
"""Smoke test of the core user path (step R0.2). Standard library only.

Flow: log in -> start an environment -> open the viewer page -> list the
instances -> wait for the tasks -> stop -> check the instance is gone.
Prints one line per step with its time and exits 0 (PASS) or 1 (FAIL).
Run it before and after every refactor step.

Against a real system (the environment must already exist, for example one of
the demo environments; use --discover to list the objects):

    python3 tools/smoke.py --auth-url https://pve1.daas-design.de:8443/auth \\
        --daas-url https://pve1.daas-design.de --user you@example.org \\
        --password '...' --env-id 1 --env-name demo --cafile /etc/nginx/ssl/daas-ca.crt

Without a system, check the script itself against a fake server:

    python3 tools/smoke.py --selftest

The password can also come from DAAS_SMOKE_PASSWORD. The script only touches
the environment you name and stops it again at the end.
"""

import argparse
import json
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class StepFailed(Exception):
    """A smoke step did not get the answer it needs."""


class Client:
    """Tiny HTTP client for the auth service and the DaaS backend."""

    def __init__(self, auth_url, daas_url, cafile=None, insecure=False, timeout=60):
        self.auth_url = auth_url.rstrip("/")
        self.daas_url = daas_url.rstrip("/")
        self.timeout = timeout
        self.token = ""
        ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
        if insecure:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))

    def _send(self, req):
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            return err.code, err.headers.get("Content-Type", ""), err.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError) as err:
            raise StepFailed(f"cannot reach {req.full_url}: {err}") from err

    def login(self, user, password, client_id, scope):
        body = urllib.parse.urlencode(
            {"grant_type": "password", "username": user, "password": password, "client_id": client_id, "scope": scope}
        ).encode()
        req = urllib.request.Request(
            f"{self.auth_url}/oauth2/user/token", data=body, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded", "X-Request-ID": f"smoke-{uuid.uuid4().hex[:8]}"},
        )
        status, _, text = self._send(req)
        if status != 200:
            raise StepFailed(f"login answered {status}")
        data = json.loads(text)
        self.token = f"{data.get('token_type', 'Bearer')} {data['access_token']}"

    def daas(self, path, fields=None):
        """POST form fields (multipart, like the frontend) and return the parsed JSON body."""
        boundary = uuid.uuid4().hex
        parts = []
        for key, value in (fields or {}).items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n')
        body = ("".join(parts) + f"--{boundary}--\r\n").encode()
        req = urllib.request.Request(
            self.daas_url + path, data=body, method="POST",
            headers={
                "Authorization": self.token,
                "Accept": "application/json",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "X-Request-ID": f"smoke-{uuid.uuid4().hex[:8]}",
            },
        )
        status, _, text = self._send(req)
        try:
            data = json.loads(text)
        except ValueError as err:
            raise StepFailed(f"{path} answered {status} without JSON") from err
        if status != 200 or data.get("response_code") != 200:
            raise StepFailed(f"{path} answered {status}, response_code={data.get('response_code')}, {data.get('sys_log') or data.get('error_message') or ''}")
        return data

    def get_page(self, url, with_token=True):
        if url.startswith("/"):
            url = self.daas_url + url
        headers = {"Accept": "text/html"}
        if with_token:
            headers["Authorization"] = self.token
        return self._send(urllib.request.Request(url, headers=headers))


def run(args) -> int:
    client = Client(args.auth_url, args.daas_url, args.cafile, args.insecure, args.timeout)
    results: list[tuple[str, bool, float, str]] = []
    state: dict = {}

    def step(name, fn):
        started = time.monotonic()
        try:
            note = fn() or ""
            results.append((name, True, time.monotonic() - started, str(note)))
            return True
        except (StepFailed, KeyError, ValueError) as err:
            results.append((name, False, time.monotonic() - started, f"{type(err).__name__}: {err}"))
            return False

    def login():
        client.login(args.user, args.password, args.client_id, args.scope)

    def discover():
        data = client.daas("/phases/object_list", {"detailed": "on"})
        items = data.get("response_data")
        if not isinstance(items, list):
            return json.dumps(items)[:300]
        lines = [f"{i.get('daas_id', '')[:18]:<18} {i.get('daas_name', ''):<22} {i.get('daas_type', ''):<13} owner={i.get('daas_owner')}" for i in items]
        return "\n" + "\n".join("      " + line for line in lines)

    def vm_list():
        data = client.daas("/vm/list")
        return f"{len(data.get('response_data') or [])} vm(s)"

    def system_status():
        data = client.daas("/monitoring/get_system_status")
        status = data.get("response_data") or {}
        names = [c["name"] for c in status.get("components", []) if c.get("state") != "up"]
        return f"state {status.get('state')}" + (f", down: {names}" if names else "")

    def tasks_ok():
        client.daas("/tasks/status")

    def start():
        if args.mode == "baseimage":
            data = client.daas("/phases/baseimage_start", {"id": args.env_id, "connect": "on"})
        else:
            data = client.daas("/phases/environment_start", {"id": args.env_id, "name": args.env_name, "connect": "on"})
        state["viewer_url"] = data.get("response_url", "")
        state["instance"] = str(data.get("id_instance", ""))
        if not state["viewer_url"] or not state["instance"]:
            raise StepFailed("start returned no viewer url or instance id")
        return f"instance {state['instance']}"

    def viewer():
        # The viewer address answers a login token with the address of the page for one ticket;
        # the browser loads that page in an iframe, which cannot send the token
        status, _, text = client.get_page(state["viewer_url"])
        page_url = json.loads(text).get("response_url", "") if status == 200 else ""
        if not page_url:
            raise StepFailed(f"viewer address answered {status} without a page address")
        status, ctype, text = client.get_page(page_url, with_token=False)
        if status != 200 or "html" not in ctype.lower() or len(text) < 100:
            raise StepFailed(f"viewer page answered {status} ({ctype}, {len(text)} bytes)")
        again, _, _ = client.get_page(page_url, with_token=False)
        if again == 200:
            raise StepFailed("the one-time ticket opened the viewer page a second time")
        return f"{len(text)} bytes, ticket used once"

    def listed():
        data = client.daas("/inst/list")
        if state["instance"] not in json.dumps(data.get("response_data")):
            raise StepFailed("started instance is not in /inst/list")

    def wait_tasks():
        deadline = time.monotonic() + args.task_wait
        while True:
            data = client.daas("/tasks/status")
            # response_data is {"running": [task, ...], "final": [...]}
            running = (data.get("response_data") or {}).get("running", [])
            ours = [t for t in running if state["instance"] in json.dumps(t)]
            if not ours:
                return f"{len(running)} other task(s) running"
            if time.monotonic() > deadline:
                raise StepFailed(f"{len(ours)} task(s) of this instance still running after {args.task_wait}s")
            time.sleep(2)

    def stop():
        if args.mode == "baseimage":
            client.daas("/phases/baseimage_stop", {"id_instance": state["instance"], "force": "on"})
        else:
            client.daas("/phases/environment_stop", {"id": args.env_id, "name": args.env_name, "force": "on"})

    def gone():
        data = client.daas("/inst/list")
        if state["instance"] in json.dumps(data.get("response_data")):
            raise StepFailed("instance still listed after stop")

    if not step("login", login):
        return report(results)
    if args.discover:
        step("discover objects", discover)
        return report(results)
    step("backend accepts the token (/tasks/status)", tasks_ok)
    if args.check_vm:
        step("hypervisor answers (/vm/list, read-only)", vm_list)
    if args.check_system:
        step("system status (/monitoring/get_system_status, read-only)", system_status)
    if step(f"start {args.mode}", start):
        try:
            step("viewer page loads", viewer)
            step("instance is listed", listed)
            step("tasks finish", wait_tasks)
        finally:
            if args.keep:
                print(f"Left running (--keep): instance {state.get('instance')}; stop it in the dashboard")
            else:
                step(f"stop {args.mode}", stop)
        if not args.keep:
            step("instance is gone", gone)
    return report(results)


def report(results) -> int:
    width = max(len(r[0]) for r in results)
    for name, ok, secs, note in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {secs:6.2f}s  {note}")
    failed = [r for r in results if not r[1]]
    print(f"\n{'PASS' if not failed else 'FAIL'}: {len(results) - len(failed)}/{len(results)} steps, {sum(r[2] for r in results):.1f}s")
    return 1 if failed else 0


# ---------------------------------------------------------------- selftest

def fake_server(mode: str):
    """In-process fake of the auth service and the DaaS backend (same response shapes)."""
    instances: set[str] = set()
    tickets_used: set[str] = set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _json(self, code, body):
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _ok(self, **kw):
            self._json(200, {"response_code": 200, "response_data": kw.pop("data", {}), "error_message": "", "sys_log": "", **kw})

        def do_GET(self):
            if self.path.startswith("/viewer/template/") and self.headers.get("Authorization", "").startswith("Bearer "):
                self._ok(response_url=f"http://127.0.0.1:{self.server.server_port}/viewer/page/ticket-1")
            elif self.path == "/auth/oauth2/user/session" and self.headers.get("Authorization", "").startswith("Bearer "):
                self._json(200, {"user_id": 1, "role": "user"})
            elif self.path == "/whoami" and self.headers.get("Authorization", "").startswith("Bearer "):
                self._ok(user_id=1, role="user")
            elif self.path == "/api/docs.json":
                self._json(200, {"routes": []})
            elif self.path == "/viewer/page/ticket-1" and "ticket-1" not in tickets_used:
                tickets_used.add("ticket-1")
                raw = ("<html><body>" + "guacamole viewer " * 10 + "</body></html>").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                self._json(403, {})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode()
            if self.path == "/auth/oauth2/user/token":
                form = urllib.parse.parse_qs(body)
                if form.get("password") == ["secret"] and form.get("grant_type") == ["password"]:
                    self._json(200, {"access_token": "t0k", "token_type": "Bearer", "refresh_token": "r"})
                else:
                    self._json(401, {"error": "invalid_grant"})
                return
            if not self.headers.get("Authorization", "").startswith("Bearer "):
                self._json(401, {})
                return
            if self.path == "/tasks/status":
                self._ok(data={"running": [], "final": []})
            elif self.path == "/monitoring/get_system_status":
                self._ok(data={"state": "up", "components": [{"name": "daas", "state": "up"}]})
            elif self.path == "/vm/list":
                self._ok(data=[{"vmid": 100}])
            elif self.path == "/phases/baseimage_start":
                if 'name="id"' not in body:
                    self._json(400, {"response_code": 400})
                    return
                instances.add("inst-42")
                self._ok(response_url=f"http://127.0.0.1:{self.server.server_port}/viewer/template/inst-42", id_instance="inst-42")
            elif self.path == "/phases/baseimage_stop":
                if 'name="id_instance"' not in body:
                    self._json(400, {"response_code": 400})
                    return
                if mode != "stop-broken":
                    instances.discard("inst-42")
                self._ok(response_url="-")
            elif self.path == "/phases/environment_start":
                if "multipart/form-data" not in self.headers.get("Content-Type", "") or 'name="id"' not in body:
                    self._json(400, {"response_code": 400})
                    return
                instances.add("inst-42")
                self._ok(response_url=f"http://127.0.0.1:{self.server.server_port}/viewer/template/inst-42", id_instance="inst-42")
            elif self.path == "/inst/list":
                self._ok(data=sorted(instances))
            elif self.path == "/phases/environment_stop":
                if mode != "stop-broken":
                    instances.discard("inst-42")
                self._ok(response_url="-")
            elif self.path == "/phases/object_list":
                self._ok(data=[{"daas_id": "contx11", "daas_name": "x11container", "daas_type": "docker-image", "daas_owner": 0}])
            else:
                self._json(404, {"response_code": 404})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def selftest() -> int:
    ok = True
    for label, mode, password, expect in [
        ("healthy system", "ok", "secret", 0),
        ("healthy system, base image mode", "ok-baseimage", "secret", 0),
        ("wrong password is reported", "ok", "wrong", 1),
        ("instance not removed by stop is reported", "stop-broken", "secret", 1),
    ]:
        server = fake_server(mode)
        base = f"http://127.0.0.1:{server.server_port}"
        args = argparse.Namespace(
            auth_url=f"{base}/auth", daas_url=base, user="u", password=password, client_id="test-client",
            scope="user", env_id="demo", env_name="demo", cafile=None, insecure=False, timeout=10,
            task_wait=5, discover=False, keep=False, check_vm=True, check_system=True, mode="baseimage" if mode == "ok-baseimage" else "environment",
        )
        print(f"--- selftest: {label}")
        code = run(args)
        server.shutdown()
        if code != expect:
            print(f"SELFTEST FAILED: expected exit {expect}, got {code}")
            ok = False
        print()
    print("SELFTEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--auth-url", help="base URL of the auth service, e.g. https://host:8443/auth")
    ap.add_argument("--daas-url", help="base URL of the DaaS backend, e.g. https://host")
    ap.add_argument("--user")
    ap.add_argument("--password", default=os.environ.get("DAAS_SMOKE_PASSWORD", ""))
    ap.add_argument("--client-id", default="test-client")
    ap.add_argument("--scope", default="user", choices=["user", "admin"], help="login tab used by the frontend")
    ap.add_argument("--mode", choices=["environment", "baseimage"], default="environment",
                    help="what to start: an environment (id and name) or a base image (id only)")
    ap.add_argument("--env-id", help="id of the environment or base image to start, e.g. contx11")
    ap.add_argument("--env-name", help="name of the environment (not needed for --mode baseimage)")
    ap.add_argument("--cafile", help="CA file, e.g. /etc/nginx/ssl/daas-ca.crt")
    ap.add_argument("--insecure", action="store_true", help="do not verify TLS (testing only)")
    ap.add_argument("--timeout", type=int, default=60, help="seconds per request")
    ap.add_argument("--task-wait", type=int, default=120, help="seconds to wait for tasks to finish")
    ap.add_argument("--check-vm", action="store_true", help="also call /vm/list (read-only) to check the hypervisor")
    ap.add_argument("--check-system", action="store_true", help="also call /monitoring/get_system_status (read-only, admin)")
    ap.add_argument("--keep", action="store_true", help="leave the started instance running (to look at it, stop it in the dashboard)")
    ap.add_argument("--discover", action="store_true", help="log in and list objects, then stop")
    ap.add_argument("--selftest", action="store_true", help="test this script against a fake server")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.user and sys.stdin.isatty():
        args.user = input("Login e-mail: ").strip()
    if not args.password and sys.stdin.isatty():
        import getpass

        args.password = getpass.getpass("Password: ")
    needed = ["auth_url", "daas_url", "user", "password"]
    if not args.discover:
        needed += ["env_id"] + (["env_name"] if args.mode == "environment" else [])
    missing = [n for n in needed if not getattr(args, n)]
    if missing:
        ap.error("missing: " + ", ".join("--" + m.replace("_", "-") for m in missing))
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
