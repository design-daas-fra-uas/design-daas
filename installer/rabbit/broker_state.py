"""Prints the users, connections and queues of the running broker.

Run as root with the backend's python (the secret key file is readable by root only):

    /daas/design-daas/src/.venv/bin/python3 /daas/design-daas/installer/rabbit/broker_state.py

It signs in to the management API as the backend does: with the account `daas-backend` when
`remove_guest` is on, else as `guest`.
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.request

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
sys.path.insert(0, SRC)

# pylint: disable=wrong-import-position
from app.daas.messaging.instance_broker import load_broker_key  # noqa: E402
from app.daas.messaging.qmsg.common.qmsg_login import derive_backend_login  # noqa: E402

URL = "http://127.0.0.1:15672/api/"


def get(what: str, user: str, password: str):
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    request = urllib.request.Request(URL + what)
    request.add_header("Authorization", "Basic " + token)
    return json.load(urllib.request.urlopen(request, timeout=5))


def main() -> int:
    key_file = os.path.join(SRC, "data", "secrets", "broker.key")
    try:
        with open(key_file, encoding="ascii"):
            pass
    except FileNotFoundError:
        print(f"no key file {key_file}: the backend has not made logins yet")
        return 1
    except PermissionError:
        print(f"cannot read {key_file}: run this as root")
        return 1
    account = derive_backend_login(load_broker_key(key_file))
    for user, password in ((account.user, account.password), ("guest", "guest")):
        try:
            get("overview", user, password)
        except urllib.error.HTTPError:
            continue
        print(f"signed in as {user}")
        break
    else:
        print("no account signs in: is the broker running?")
        return 1
    print("users:", sorted(row["name"] for row in get("users", user, password)))
    for row in get("connections", user, password):
        print("connection:", row["user"], row["peer_host"])
    for row in get("queues", user, password):
        print("queue:", row["name"], "consumers", row.get("consumers"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
