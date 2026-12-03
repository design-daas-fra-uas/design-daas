"""Tries to break the isolation of the instance logins on a throwaway broker.

Starts the rabbit image as a test container (ports on 127.0.0.1 only, so the running daas-0-rabbit
is not touched), makes the logins of two container instances exactly as the backend does, and
checks what one of them can and cannot do. Run as root (docker) with the backend's python:

    ../../src/.venv/bin/python3 isolation_check.py [image]

Exit code 0: every check passed.
"""

import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

# pylint: disable=wrong-import-position
import pika  # noqa: E402
import pika.exceptions  # noqa: E402

from app.daas.messaging.broker_admin import BrokerAdmin, BrokerConfig  # noqa: E402
from app.daas.messaging.qmsg.common.qmsg_login import (  # noqa: E402
    HEARTBEAT_EXCHANGE,
    REPLIES_EXCHANGE,
    derive_backend_login,
    derive_login,
)

NAME = "daas-0-rabbit-isolation"
AMQP_PORT = 25672
API_PORT = 25673
KEY = bytes(range(32))
RESULTS: list[tuple[bool, str]] = []


def check(ok: bool, what: str) -> None:
    RESULTS.append((ok, what))
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}")


def refused(action) -> bool:
    """The broker refuses the action (403 ACCESS_REFUSED closes the channel or the connection)"""
    try:
        action()
    except (
        pika.exceptions.ChannelClosedByBroker,
        pika.exceptions.ConnectionClosedByBroker,
        pika.exceptions.ProbableAccessDeniedError,
    ) as exe:
        return (
            "ACCESS_REFUSED" in str(exe)
            or "403" in str(exe)
            or "access" in str(exe).lower()
        )
    except pika.exceptions.AMQPError:
        return True
    return False


def connect(user: str, password: str) -> pika.BlockingConnection:
    return pika.BlockingConnection(
        pika.ConnectionParameters(
            "127.0.0.1", AMQP_PORT, credentials=pika.PlainCredentials(user, password)
        )
    )


def wait_for_api() -> None:
    for _ in range(60):
        request = urllib.request.Request(f"http://127.0.0.1:{API_PORT}/api/overview")
        request.add_header("Authorization", "Basic Z3Vlc3Q6Z3Vlc3Q=")  # guest:guest
        try:
            urllib.request.urlopen(request, timeout=3).read()
            return
        except (urllib.error.URLError, OSError):
            time.sleep(2)
    raise SystemExit("the broker did not come up")


def api_status(user: str, password: str) -> int:
    import base64

    request = urllib.request.Request(f"http://127.0.0.1:{API_PORT}/api/overview")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    request.add_header("Authorization", f"Basic {token}")
    try:
        return urllib.request.urlopen(request, timeout=5).status
    except urllib.error.HTTPError as exe:
        return exe.code


def run(image: str) -> int:
    subprocess.run(["docker", "rm", "-f", NAME], capture_output=True, check=False)
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            NAME,
            "-p",
            f"127.0.0.1:{AMQP_PORT}:5672",
            "-p",
            f"127.0.0.1:{API_PORT}:15672",
            image,
        ],
        check=True,
        capture_output=True,
    )
    try:
        print(f"Waiting for the broker ({image})")
        wait_for_api()
        return asyncio.run(checks())
    finally:
        subprocess.run(["docker", "rm", "-f", NAME], capture_output=True, check=False)


async def checks() -> int:
    admin = BrokerAdmin(BrokerConfig(api_url=f"http://127.0.0.1:{API_PORT}"))
    one, two = derive_login(KEY, "daas.app1"), derive_login(KEY, "daas.app2")
    await admin.ensure(one)
    await admin.ensure(two)

    # The backend's own connection (the broker's default login) makes what the agents only use
    backend = connect("guest", "guest")
    bch = backend.channel()
    bch.exchange_declare(HEARTBEAT_EXCHANGE, "topic")
    bch.exchange_declare(REPLIES_EXCHANGE, "direct")
    callback = bch.queue_declare("", exclusive=True).method.queue
    bch.queue_bind(callback, REPLIES_EXCHANGE, callback)

    print("What an instance login can do:")
    agent = connect(one.user, one.password)
    ch = agent.channel()
    check(True, "signs in with its own login")
    bch.basic_publish("", one.queue, b"command-for-1")
    time.sleep(0.3)
    method, _, body = ch.basic_get(one.queue, auto_ack=True)
    check(
        body == b"command-for-1", "reads the request the backend sent to its own queue"
    )
    ch.basic_publish(REPLIES_EXCHANGE, callback, b"answer")
    time.sleep(0.3)
    _, _, answer = bch.basic_get(callback, auto_ack=True)
    check(
        answer == b"answer",
        "its answer reaches the backend through the replies exchange",
    )
    ch.basic_publish(HEARTBEAT_EXCHANGE, "instance.heartbeat", b"{}")
    check(not agent.is_closed, "publishes heartbeats")

    print("What it cannot do:")
    bch.basic_publish("", two.queue, b"command-for-2")
    time.sleep(0.3)
    other = agent.channel()
    check(
        refused(lambda: other.basic_get(two.queue)),
        "read the queue of another instance",
    )
    other = agent.channel()
    check(
        refused(
            lambda: (
                other.basic_publish("", two.queue, b"evil"),
                other.queue_declare(two.queue, passive=True),
            )
        ),
        "publish to another instance's queue through the default exchange",
    )
    other = agent.channel()
    check(refused(lambda: other.queue_declare("my-own-queue")), "declare a queue")
    other = agent.channel()
    check(refused(lambda: other.exchange_declare("my-exchange")), "declare an exchange")
    other = agent.channel()
    check(
        refused(lambda: other.queue_delete(two.queue)),
        "delete the queue of another instance",
    )
    other = agent.channel()
    check(
        refused(
            lambda: (
                other.queue_bind(one.queue, REPLIES_EXCHANGE, "x"),
                other.queue_declare(one.queue, passive=True),
            )
        ),
        "bind queues (listen in on replies)",
    )
    check(api_status(one.user, one.password) in (401, 403), "use the management API")
    check(
        api_status("guest", "wrong") == 401,
        "the management API refuses a wrong password",
    )
    bad = False
    try:
        connect(one.user, "wrong-password")
    except pika.exceptions.AMQPError:
        bad = True
    check(bad, "sign in with a wrong password")

    # The request meant for instance 2 is still in its queue: instance 1 did not take it
    two_conn = connect(two.user, two.password)
    _, _, body2 = two_conn.channel().basic_get(two.queue, auto_ack=True)
    check(
        body2 == b"command-for-2",
        "the other instance still gets its own request, untouched",
    )

    print("Removing an instance:")
    await admin.remove(one)
    gone = False
    try:
        connect(one.user, one.password)
    except pika.exceptions.AMQPError:
        gone = True
    check(gone, "its login no longer works")
    check(
        one.user not in await admin.instance_users(),
        "it is gone from the broker's list",
    )

    backend.close()

    print("Without the default login (guest):")
    account = derive_backend_login(KEY)
    admin.use_backend_account(account)
    await admin.ensure_backend_account(account)
    await admin.remove_guest()
    gone_guest = False
    try:
        connect("guest", "guest")
    except pika.exceptions.AMQPError:
        gone_guest = True
    check(gone_guest, "guest can no longer sign in")
    check(
        api_status("guest", "guest") == 401,
        "guest can no longer use the management API",
    )
    check(api_status(account.user, account.password) == 200, "the backend account does")
    own = connect(account.user, account.password)
    check(
        own.channel().queue_declare("", exclusive=True) is not None,
        "the backend account uses the queues",
    )
    own.close()
    await admin.ensure(two)
    check(
        two.user in await admin.instance_users(),
        "the backend still makes instance logins",
    )
    two_again = connect(two.user, two.password)
    check(not two_again.is_closed, "and an instance still signs in with its own login")
    two_again.close()
    failed = [what for ok, what in RESULTS if not ok]
    print(
        f"RESULT: {'all checks passed' if not failed else 'FAILED: ' + json.dumps(failed)}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else "daas-0-rabbit"))
