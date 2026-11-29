"""Types shared by the proxy and its registry (kept apart so they do not import each other)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import datetime

from quart import Websocket
from websockets.asyncio.client import ClientConnection

from app.daas.common.model import GuacamoleConnection
from app.daas.proxy.streams import GuacamoleSocketStream, GuacamoleSocketWs


class WebsocketStats:
    """Counts socket stats"""

    def __init__(self):
        self.opcodes_per_second = 0
        self.bytes_per_second = 0
        self.blobbytes_per_second = 0
        self.blobs_per_second = 0
        self.total_opcodes = 0
        self.total_bytes = 0
        self.total_blobs = 0
        self.size_blobs = 0
        self.total_opcodes_client = 0
        self.total_opcodes_guacd = 0
        self.total_bytes_client = 0
        self.total_bytes_guacd = 0
        self.counter_client: dict[str, int] = {}
        self.counter_guacd: dict[str, int] = {}
        self.created_at = datetime.now().timestamp()
        self.difftime: float = 0

    def add(self, other):
        self.opcodes_per_second += other.opcodes_per_second
        self.total_opcodes += other.total_opcodes
        self.total_bytes += other.total_bytes
        self.total_opcodes_client += other.total_opcodes_client
        self.total_opcodes_guacd += other.total_opcodes_guacd
        self.total_blobs += other.total_blobs
        self.size_blobs += other.size_blobs
        self.total_bytes_client += other.total_bytes_client
        self.total_bytes_guacd += other.total_bytes_guacd
        self.created_at = min(self.created_at, other.created_at)
        self.difftime = datetime.now().timestamp() - self.created_at

        for key, val in other.counter_client.items():
            if key not in self.counter_client:
                self.counter_client[key] = val
            else:
                self.counter_client[key] += val
        for key, val in other.counter_guacd.items():
            if key not in self.counter_guacd:
                self.counter_guacd[key] = val
            else:
                self.counter_guacd[key] += val
        if self.difftime >= 1:
            self.blobs_per_second = self.total_blobs / self.difftime
            self.opcodes_per_second = self.total_opcodes / self.difftime
            self.bytes_per_second = self.total_bytes / self.difftime
            self.blobbytes_per_second = self.size_blobs / self.difftime

    def add_opcode_guacd_to_client(self, opcode: str, args) -> None:
        """Counts a message sent from guacd to the client"""
        size_bytes = self.__count(opcode, args)
        self.total_opcodes_guacd += 1
        self.total_bytes_guacd += size_bytes
        self.counter_guacd[opcode] = self.counter_guacd.get(opcode, 0) + 1

    def add_opcode_client_to_guacd(self, opcode: str, args) -> None:
        """Counts a message sent from the client to guacd"""
        size_bytes = self.__count(opcode, args)
        self.total_opcodes_client += 1
        self.total_bytes_client += size_bytes
        self.counter_client[opcode] = self.counter_client.get(opcode, 0) + 1

    def __count(self, opcode: str, args) -> int:
        """Updates the totals and rates of both directions, returns the size"""
        size_bytes = sum(len(arg) for arg in args)
        self.total_opcodes += 1
        self.total_bytes += size_bytes
        if opcode == "blob":
            self.total_blobs += 1
            self.size_blobs += size_bytes
        self.difftime = datetime.now().timestamp() - self.created_at
        if self.difftime > 0:
            self.opcodes_per_second = self.total_opcodes / self.difftime
            self.bytes_per_second = self.total_bytes / self.difftime
            self.blobs_per_second = self.total_blobs / self.difftime
            self.blobbytes_per_second = self.size_blobs / self.difftime
        return size_bytes

    def tojson(self) -> dict:
        """Returns the stats as dict"""
        return {
            "opcodes_per_second": self.opcodes_per_second,
            "bytes_per_second": self.bytes_per_second,
            "blobbytes_per_second": self.blobbytes_per_second,
            "blobs_per_second": self.blobs_per_second,
            "total_opcodes": self.total_opcodes,
            "total_bytes": self.total_bytes,
            "total_blobs": self.total_blobs,
            "size_blobs": self.size_blobs,
            "total_opcodes_client": self.total_opcodes_client,
            "total_opcodes_guacd": self.total_opcodes_guacd,
            "total_bytes_client": self.total_bytes_client,
            "total_bytes_guacd": self.total_bytes_guacd,
            "counter_client": self.counter_client,
            "counter_guacd": self.counter_guacd,
            "created_at": self.created_at,
            "difftime": self.difftime,
        }


@dataclass
class SocketTuple:
    """
    Describes proxy tuple for a connection
    """

    id: str
    id_instance: str
    id_owner: int
    server_socket: GuacamoleSocketStream | ClientConnection | subprocess.Popen
    client_socket: GuacamoleSocketWs | Websocket
    connection: GuacamoleConnection
    last_seen_guacd: datetime
    last_seen_client: datetime
    stats: WebsocketStats

    def tojson(self):
        """Converts object to json"""
        return {
            "id": self.id,
            "id_instance": self.id_instance,
            "last_seen_guacd": self.last_seen_guacd,
            "last_seen_client": self.last_seen_client,
            "stats": self.stats.tojson(),
        }
