#!/usr/bin/env python3
"""Creates the standard endpoint groups in the auth service. Standard library only.

    python3 tools/permission_groups.py --auth-url https://HOST:8443/auth --cafile /etc/nginx/ssl/daas-ca.crt
    python3 tools/permission_groups.py --dry-run ...    # only say what would change

It asks for an admin login. Groups are found by name: a missing one is created, one with other
endpoints is set back to the list below. It never creates or deletes rules, so on its own it gives
nobody access: assign a group to a user or a user group on the Permissions page.

Creating or cloning needs both names: the route ("baseimage_create") and the type
("baseimage_create_container" or "baseimage_create_vm"). Starting, stopping and deleting have no
type: a user can only do that with objects they are allowed to use.
"""

import argparse
import getpass
import json
import sys
import urllib.request
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))
from smoke import Client, StepFailed  # noqa: E402

CREATE = ("baseimage_create", "baseimage_clone", "baseimage_create_from_app", "baseimage_clone_from_app")
LIFECYCLE = ("baseimage_start", "baseimage_stop", "baseimage_delete", "baseimage_finalize")


def typed(kind):
    return [name for route in CREATE for name in (route, f"{route}_{kind}")]


GROUPS = {
    "Basic access": (
        "Dashboard, own quota, object lists and the remote desktop viewer",
        ["dashboard_info", "get_quota", "limits_get", "baseimage_list", "baseimage_object_status",
         "environment_get", "environments_get", "viewer_template", "viewer_connect", "viewer_disconnect",
         "app_list", "app_get", "files_list", "files_get", "task_status"],
    ),
    "Manage containers": (
        "Create, clone, start, stop and delete containers",
        [*typed("container"), *LIFECYCLE, "container_start", "container_stop", "container_logs"],
    ),
    "Manage VMs": (
        "Create, clone, start, stop, delete and snapshot virtual machines",
        [*typed("vm"), *LIFECYCLE, "vmcreate", "vmclone", "vmstart", "vmstop", "vmdelete", "vmstatus",
         "vmconfig_get", "vmsnapshot_list", "vmsnapshot_create", "vmsnapshot_rollback"],
    ),
    "Manage environments": (
        "Create, configure, run and delete environments",
        ["environment_create", "environment_delete", "environment_start", "environment_run",
         "environment_stop", "environment_finalize", "environment_get", "environments_get",
         "cfg_set_target", "cfg_applist", "cfg_tasklist", "cfg_from_app"],
    ),
    "Manage own apps and files": (
        "Upload, change and delete own files and apps",
        ["files_list", "files_get", "files_create", "files_update", "files_delete",
         "app_list", "app_get", "app_create", "app_update", "app_delete"],
    ),
    "Use inside instances": (
        "Run apps and commands, upload files and change the resolution in a running instance",
        ["vminvoke_app", "vminvoke_cmd", "vminvoke_ssh", "vminvoke_action", "vminvoke_resolution",
         "vminvoke_ospackage", "vminvoke_upload", "vminvoke_list", "vminvoke_test_icmp", "vminvoke_test_ssh"],
    ),
    "Manage tasks": ("See and stop tasks", ["task_get", "task_list", "task_status", "task_stop"]),
    "Monitoring": (
        "The monitoring pages",
        ["get_monitor_info", "get_monitor_info_tasks", "get_monitor_info_apps", "get_monitor_info_files",
         "get_monitor_info_websockets", "get_monitor_info_host", "get_monitor_info_objects",
         "get_monitor_info_utilization", "get_monitor_info_limits"],
    ),
    "Advanced: shared apps and files": (
        "Change apps and files that every user sees",
        ["files_create_shared", "files_update_shared", "files_delete_shared",
         "app_create_shared", "app_update_shared", "app_delete_shared"],
    ),
    "Advanced: Docker host": (
        "Images and containers of the whole host",
        ["docker_daemon_info", "docker_image_list", "docker_image_inspect", "docker_image_build",
         "docker_image_create", "docker_image_create_root", "docker_image_clone", "docker_image_delete",
         "container_list"],
    ),
    "Advanced: VM host": (
        "All virtual machines of the host, their hardware setup and network",
        ["vmlist", "vmconfig_set_pre_install", "vmconfig_set_post_install", "vmtemplate_convert",
         "node_vmconfigure_dhcp", "node_vmconfigure_iptables"],
    ),
}


class Auth:
    """The permission API of the auth service"""

    def __init__(self, client):
        self.client = client

    def call(self, method, path, payload=None):
        req = urllib.request.Request(
            self.client.auth_url + path,
            data=None if payload is None else json.dumps(payload).encode(),
            method=method,
            headers={"Authorization": self.client.token, "Content-Type": "application/json"},
        )
        status, _, text = self.client._send(req)
        if status not in (200, 201, 204):
            raise StepFailed(f"{method} {path} answered {status}: {text[:200]}")
        return json.loads(text) if text else None


def apply(auth, dry_run=False, say=print):
    ids = {e["functionName"]: e["id"] for e in auth.call("GET", "/endpoints")}
    unknown = sorted({n for _, names in GROUPS.values() for n in names if n not in ids})
    if unknown:
        raise StepFailed("the auth service does not know: " + ", ".join(unknown))
    existing = {g["name"]: g for g in auth.call("GET", "/endpoint_groups")}
    for name, (description, names) in GROUPS.items():
        wanted = sorted({ids[n] for n in names})
        group = existing.get(name)
        if group is None:
            say(f"create    {name} ({len(wanted)} endpoints)")
            if not dry_run:
                auth.call("POST", "/endpoint_group", {"name": name, "description": description, "endpointIds": wanted})
        elif sorted(group["endpointIds"]) != wanted:
            say(f"update    {name} ({len(wanted)} endpoints)")
            if not dry_run:
                auth.call("PATCH", f"/endpoint_group/{group['id']}", {"description": description, "endpointIds": wanted})
        else:
            say(f"unchanged {name}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--auth-url", required=True, help="base URL of the auth service, e.g. https://host:8443/auth")
    ap.add_argument("--cafile", help="CA file, e.g. /etc/nginx/ssl/daas-ca.crt")
    ap.add_argument("--user", help="admin e-mail")
    ap.add_argument("--client-id", default="test-client")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    user = args.user or input("Admin e-mail: ").strip()
    client = Client(args.auth_url, "", args.cafile)
    try:
        client.login(user, getpass.getpass("Password: "), args.client_id, "admin")
        apply(Auth(client), args.dry_run)
    except StepFailed as err:
        print(f"FAILED: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
