"""
This module defines the HeartbeatSender class, which sends periodic heartbeat signals
to indicate that the client is online.
"""

from dataclasses import asdict, dataclass
from datetime import datetime
import json
import asyncio
import threading
import logging
import pika
from typing import Optional

from common.qmsg_login import LoginSource
from common.qmsg_model import HeartbeatMessage
from common.qmsg_tools import QMessageTools


@dataclass
class HeartbeatSenderConfig:
    """
    Configuration dataclass for HeartbeatServer.
    Holds the RabbitMQ connection details and operational parameters.
    """

    rabbitmq_host: str = "localhost"
    exchange_name: str = "heartbeat"
    routing_key: str = "instance.heartbeat"
    heartbeat_timeout: int = 1
    reconnect_time: int = 5
    force_name: str = ""
    force_ip: str = ""
    log_topic: str = "HeartbeatServer"


# The broker did not accept the login
REFUSED = (
    pika.exceptions.ProbableAuthenticationError,
    pika.exceptions.ProbableAccessDeniedError,
)


class HeartbeatSender:
    """
    The HeartbeatSender class sends periodic heartbeat messages to a RabbitMQ topic to
    indicate that the client is online.
    """

    def __init__(self, config: HeartbeatSenderConfig) -> None:
        """
        Initialize the HeartbeatSender with the provided RabbitMQ connection details.
        """
        if config is None:
            raise ValueError("Config cannot be None")

        self.config: HeartbeatSenderConfig = config
        self.tools = QMessageTools()
        self.name = self.config.force_name
        if self.name == "":
            self.name = self.tools.get_own_name()
        self.ip_address = self.config.force_ip
        if self.ip_address == "":
            self.ip_address = self.tools.get_own_ip()
        self.login = None
        self._login_known = False
        self._source = LoginSource()
        self.logger = logging.getLogger(self.config.log_topic)
        self.connection: Optional[pika.BlockingConnection] = None
        self.channel: Optional[pika.channel.Channel] = None
        self.task: Optional[asyncio.Task] = None
        self._stop_event = threading.Event()

    def connect(self) -> None:
        """
        Establish a connection to RabbitMQ. If the connection fails, retry after a delay.
        """
        while not self._stop_event.is_set():
            try:
                self.__choose_login()
                self.connection = pika.BlockingConnection(self.__parameters())
                if self.connection is not None:
                    self.channel = self.connection.channel()
                    if self.channel is not None:
                        # An instance login may not declare anything: the backend declares
                        # the exchange, this only publishes to it
                        if self.login is None:
                            self.channel.exchange_declare(
                                exchange=self.config.exchange_name,
                                exchange_type="topic",
                            )
                        self.__log_info(
                            f"Connected to RabbitMQ at {self.config.rabbitmq_host}",
                        )
                        self._source.accepted()
                        break
            except pika.exceptions.AMQPError as exe:
                if isinstance(exe, REFUSED):
                    self._source.refused(self.login)
                self.__log_error(
                    f"Connection failed, retrying in {self.config.reconnect_time} seconds... Error: {exe}",
                )
                self._stop_event.wait(self.config.reconnect_time)

    def __choose_login(self) -> None:
        """The first time the agent waits a moment for its login (a virtual machine gets it from
        the backend a little after it boots); later it takes what there is"""
        if not self._login_known:
            self.login = self._source.wait()
            self._login_known = True
        else:
            self.login = self._source.get()

    def __parameters(self) -> pika.ConnectionParameters:
        if self.login is None:
            return pika.ConnectionParameters(host=self.config.rabbitmq_host)
        return pika.ConnectionParameters(
            host=self.config.rabbitmq_host,
            credentials=pika.PlainCredentials(self.login.user, self.login.password),
        )

    def close(self) -> None:
        """
        Close the connection, ignoring errors of an already broken one.
        """
        try:
            if self.connection is not None and self.connection.is_open:
                self.connection.close()
        except pika.exceptions.AMQPError as exe:
            self.__log_error(f"Error on close: {exe}")
        self.connection = None
        self.channel = None

    def send_heartbeat(self) -> None:
        """
        Send a heartbeat message to the RabbitMQ exchange every heartbeat_timeout
        seconds. Runs in its own thread, which owns the connection (pika is not
        thread-safe).
        """
        while not self._stop_event.is_set():
            if self.channel is None:
                self.connect()
            try:
                if self.channel is not None and self._source.get() != self.login:
                    # The backend delivered a login after the agent had connected without one
                    self.__log_info("Login changed, reconnecting")
                    self.close()
                if self.channel is not None:
                    # Re-read: dhcp may hand out the reserved address after start
                    if self.config.force_ip == "":
                        self.ip_address = self.tools.get_own_ip()
                    message = HeartbeatMessage(
                        datetime.now().timestamp(), self.name, self.ip_address
                    )
                    self.__log_info(f"Send heartbeat: {message}")
                    self.channel.basic_publish(
                        exchange=self.config.exchange_name,
                        routing_key=self.config.routing_key,
                        body=json.dumps(asdict(message)),
                    )
                    # Answer the broker's heartbeats between two messages
                    self.connection.process_data_events(time_limit=0)
            except pika.exceptions.AMQPError as exe:
                self.__log_error(
                    f"Failed to send heartbeat, reconnecting... Error: {exe}"
                )
                self.close()
            self._stop_event.wait(self.config.heartbeat_timeout)
        self.close()

    async def start(self) -> None:
        """
        Start the HeartbeatSender as an asynchronous task.
        """
        if self.task is None or self.task.done():
            self._stop_event.clear()
            self.task = asyncio.create_task(asyncio.to_thread(self.send_heartbeat))
            self.__log_info("HeartbeatSender task started.")

    async def stop(self) -> None:
        """
        Stop the HeartbeatSender and its associated task.
        """
        if self.task is not None:
            self._stop_event.set()
            await self.task
            self.__log_info("HeartbeatSender task stopped.")

    def __log_info(self, msg: str):
        pass

    def __log_error(self, msg: str):
        pass
