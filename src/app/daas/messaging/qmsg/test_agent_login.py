"""The agent connects with the login it was started with, and without one as before."""

import os
import sys
import unittest
from unittest import mock

# The agent runs from its own folder, with flat imports (see runner_instance.py)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# pylint: disable=wrong-import-position,import-error
from common.qmsg_login import REPLIES_EXCHANGE, derive_login  # noqa: E402
from receiver.qmsg_rpc_receiver import RpcReceiver, RpcReceiverConfig  # noqa: E402
from sender.qmsg_heartbeat_sender import (  # noqa: E402
    HeartbeatSender,
    HeartbeatSenderConfig,
)

LOGIN = derive_login(bytes(range(32)), "daas.app1")


def receiver(env):
    with mock.patch.dict(os.environ, env, clear=True):
        return RpcReceiver(
            owner=mock.Mock(),
            config=RpcReceiverConfig(force_name="n", force_ip="172.17.0.9"),
        )


def sender(env):
    with mock.patch.dict(os.environ, env, clear=True):
        return HeartbeatSender(
            HeartbeatSenderConfig(force_name="n", force_ip="172.17.0.9")
        )


def connect(component):
    with mock.patch("pika.BlockingConnection") as connection:
        component.connect()
    return connection.call_args.args[0], connection.return_value.channel.return_value


class RpcReceiverLoginTest(unittest.TestCase):
    def test_with_a_login_it_signs_in_and_reads_only_the_queue_it_was_given(self):
        component = receiver(LOGIN.env())
        params, channel = connect(component)
        self.assertEqual(params.credentials.username, LOGIN.user)
        self.assertEqual(params.credentials.password, LOGIN.password)
        self.assertEqual(component.queue_name, LOGIN.queue)
        # it may not declare anything: the backend made the queue
        channel.queue_declare.assert_not_called()

    def test_with_a_login_the_reply_goes_through_the_replies_exchange(self):
        component = receiver(LOGIN.env())
        channel = mock.Mock()
        props = mock.Mock(reply_to="amq.gen-x", correlation_id="c")
        component.send_reply(channel, mock.Mock(delivery_tag=1), props, _response())
        self.assertEqual(
            channel.basic_publish.call_args.kwargs["exchange"], REPLIES_EXCHANGE
        )
        self.assertEqual(
            channel.basic_publish.call_args.kwargs["routing_key"], "amq.gen-x"
        )

    def test_without_a_login_it_works_as_images_before_this_change(self):
        component = receiver({})
        params, channel = connect(component)
        self.assertEqual(params.credentials.username, "guest")
        self.assertEqual(component.queue_name, "172.17.0.9")
        channel.queue_declare.assert_called_once_with(queue="172.17.0.9")
        channel = mock.Mock()
        props = mock.Mock(reply_to="amq.gen-x", correlation_id="c")
        component.send_reply(channel, mock.Mock(delivery_tag=1), props, _response())
        self.assertEqual(channel.basic_publish.call_args.kwargs["exchange"], "")


class HeartbeatSenderLoginTest(unittest.TestCase):
    def test_with_a_login_it_signs_in_and_declares_nothing(self):
        component = sender(LOGIN.env())
        params, channel = connect(component)
        self.assertEqual(params.credentials.username, LOGIN.user)
        channel.exchange_declare.assert_not_called()

    def test_without_a_login_it_declares_the_exchange_as_before(self):
        component = sender({})
        params, channel = connect(component)
        self.assertEqual(params.credentials.username, "guest")
        channel.exchange_declare.assert_called_once()


def _response():
    from common.qmsg_model import RpcResponse  # noqa: E402

    return RpcResponse(
        0.0, None, "n", "172.17.0.9", {"code": 0, "std_out": "", "std_err": ""}
    )
