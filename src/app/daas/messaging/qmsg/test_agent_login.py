"""The agent connects with the login it was given, and without one as before."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# The agent runs from its own folder, with flat imports (see runner_instance.py)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# pylint: disable=wrong-import-position,import-error
import common.qmsg_login as qmsg_login  # noqa: E402
import receiver.qmsg_rpc_receiver as rpc_module  # noqa: E402
import sender.qmsg_heartbeat_sender as heartbeat_module  # noqa: E402
from common.qmsg_login import (  # noqa: E402
    REPLIES_EXCHANGE,
    derive_login,
    login_file_text,
    login_from_file,
    wait_for_login,
)
from common.qmsg_model import RpcResponse  # noqa: E402

LOGIN = derive_login(bytes(range(32)), "daas.app1")
OTHER = derive_login(bytes(range(32)), "daas.app2")


class Agent:
    """Runs a test as an agent that is given `login` (None: it is given none)"""

    def __init__(self, login):
        self.login = login
        self.patches = [
            mock.patch.object(qmsg_login, "current_login", lambda: self.login),
            mock.patch.object(
                qmsg_login, "wait_for_login", lambda *a, **k: k["find"]()
            ),
        ]

    def __enter__(self):
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in self.patches:
            patch.stop()


def receiver():
    return rpc_module.RpcReceiver(
        owner=mock.Mock(),
        config=rpc_module.RpcReceiverConfig(force_name="n", force_ip="172.17.0.9"),
    )


def sender():
    return heartbeat_module.HeartbeatSender(
        heartbeat_module.HeartbeatSenderConfig(force_name="n", force_ip="172.17.0.9")
    )


def connect(component):
    with mock.patch("pika.BlockingConnection") as connection:
        component.connect()
    return connection.call_args.args[0], connection.return_value.channel.return_value


def response():
    return RpcResponse(
        0.0, None, "n", "172.17.0.9", {"code": 0, "std_out": "", "std_err": ""}
    )


def reply(component):
    channel = mock.Mock()
    props = mock.Mock(reply_to="amq.gen-x", correlation_id="c")
    component.send_reply(channel, mock.Mock(delivery_tag=1), props, response())
    return channel.basic_publish.call_args.kwargs


class RpcReceiverLoginTest(unittest.TestCase):
    def test_with_a_login_it_signs_in_and_reads_only_the_queue_it_was_given(self):
        with Agent(LOGIN):
            component = receiver()
            params, channel = connect(component)
        self.assertEqual(params.credentials.username, LOGIN.user)
        self.assertEqual(params.credentials.password, LOGIN.password)
        self.assertEqual(component.queue_name, LOGIN.queue)
        # it may not declare anything: the backend made the queue
        channel.queue_declare.assert_not_called()

    def test_with_a_login_the_reply_goes_through_the_replies_exchange(self):
        with Agent(LOGIN):
            component = receiver()
            connect(component)
        published = reply(component)
        self.assertEqual(published["exchange"], REPLIES_EXCHANGE)
        self.assertEqual(published["routing_key"], "amq.gen-x")

    def test_without_a_login_it_works_as_images_before_this_change(self):
        with Agent(None):
            component = receiver()
            params, channel = connect(component)
        self.assertEqual(params.credentials.username, "guest")
        self.assertEqual(component.queue_name, "172.17.0.9")
        channel.queue_declare.assert_called_once_with(queue="172.17.0.9")
        self.assertEqual(reply(component)["exchange"], "")

    def test_a_login_that_arrives_later_makes_it_reconnect(self):
        with Agent(None) as agent:
            component = receiver()
            connect(component)
            component.connection = mock.Mock(is_open=True)
            agent.login = LOGIN  # the backend wrote the login file
            component._RpcReceiver__consume()
        # it stopped consuming to reconnect; the next connect uses the new login
        with Agent(LOGIN):
            params, _ = connect(component)
        self.assertEqual(params.credentials.username, LOGIN.user)
        self.assertEqual(component.queue_name, LOGIN.queue)

    def test_it_keeps_consuming_while_the_login_stays_the_same(self):
        with Agent(LOGIN):
            component = receiver()
            connect(component)
            component.connection = mock.Mock(is_open=True)
            calls = []

            def process(time_limit):
                calls.append(time_limit)
                if len(calls) == 3:
                    component._stop_event.set()

            component.connection.process_data_events.side_effect = process
            component._RpcReceiver__consume()
        self.assertEqual(len(calls), 3)


class HeartbeatSenderLoginTest(unittest.TestCase):
    def test_with_a_login_it_signs_in_and_declares_nothing(self):
        with Agent(LOGIN):
            component = sender()
            params, channel = connect(component)
        self.assertEqual(params.credentials.username, LOGIN.user)
        channel.exchange_declare.assert_not_called()

    def test_without_a_login_it_declares_the_exchange_as_before(self):
        with Agent(None):
            component = sender()
            params, channel = connect(component)
        self.assertEqual(params.credentials.username, "guest")
        channel.exchange_declare.assert_called_once()


class LoginFileTest(unittest.TestCase):
    def test_the_login_file_gives_the_login_back(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broker.env"
            path.write_text(login_file_text(LOGIN), encoding="ascii")
            self.assertEqual(login_from_file(path), LOGIN)

    def test_no_file_a_broken_file_or_half_a_login_is_no_login(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broker.env"
            self.assertIsNone(login_from_file(path))
            path.write_text("garbage", encoding="ascii")
            self.assertIsNone(login_from_file(path))
            path.write_text(f"DAAS_BROKER_USER={LOGIN.user}\n", encoding="ascii")
            self.assertIsNone(login_from_file(path))

    def test_the_login_file_lies_next_to_the_code_of_the_agent(self):
        self.assertEqual(qmsg_login.AGENT_FOLDER.name, "messaging")
        self.assertTrue(
            (qmsg_login.AGENT_FOLDER / "qmsg" / "common" / "qmsg_login.py").exists()
        )

    def test_the_environment_wins_over_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broker.env"
            path.write_text(login_file_text(OTHER), encoding="ascii")
            with (
                mock.patch.dict(os.environ, LOGIN.env()),
                mock.patch.object(qmsg_login, "AGENT_FOLDER", Path(folder)),
            ):
                self.assertEqual(qmsg_login.current_login(), LOGIN)


class WaitForLoginTest(unittest.TestCase):
    def test_it_waits_until_the_login_arrives(self):
        answers = iter([None, None, LOGIN])
        slept = []
        self.assertEqual(wait_for_login(10, lambda: next(answers), slept.append), LOGIN)
        self.assertEqual(slept, [1.0, 1.0])

    def test_it_gives_up_after_the_time_and_returns_no_login(self):
        slept = []
        self.assertIsNone(wait_for_login(3, lambda: None, slept.append))
        self.assertEqual(len(slept), 3)

    def test_it_does_not_wait_when_it_has_a_login(self):
        slept = []
        self.assertEqual(wait_for_login(10, lambda: LOGIN, slept.append), LOGIN)
        self.assertEqual(slept, [])


class RefusedLoginTest(unittest.TestCase):
    """A login that the broker keeps refusing is given up until the login changes."""

    def test_after_three_refusals_the_default_login_is_used(self):
        with Agent(LOGIN):
            source = qmsg_login.LoginSource()
            for _ in range(2):
                source.refused(LOGIN)
            self.assertEqual(source.get(), LOGIN)
            source.refused(LOGIN)
            self.assertIsNone(source.get())

    def test_a_new_login_is_tried_again(self):
        with Agent(LOGIN) as agent:
            source = qmsg_login.LoginSource()
            for _ in range(3):
                source.refused(LOGIN)
            agent.login = OTHER
            self.assertEqual(source.get(), OTHER)

    def test_a_success_starts_the_count_again(self):
        with Agent(LOGIN):
            source = qmsg_login.LoginSource()
            source.refused(LOGIN)
            source.refused(LOGIN)
            source.accepted()
            source.refused(LOGIN)
            self.assertEqual(source.get(), LOGIN)

    def test_the_receiver_gives_up_a_refused_login_and_connects_with_the_default_one(
        self,
    ):
        import pika.exceptions

        with Agent(LOGIN):
            component = receiver()
            component._stop_event = mock.Mock()
            component._stop_event.is_set.return_value = False
            attempts = []

            def blocking_connection(params):
                attempts.append(params.credentials.username)
                if params.credentials.username != "guest":
                    raise pika.exceptions.ProbableAuthenticationError()
                return mock.MagicMock()

            with mock.patch("pika.BlockingConnection", blocking_connection):
                component.connect()
        self.assertEqual(attempts, [LOGIN.user] * 3 + ["guest"])
