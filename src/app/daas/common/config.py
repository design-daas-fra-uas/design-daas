from dataclasses import dataclass


@dataclass(kw_only=True)
class DatabaseConfig:
    """Config for databases"""

    # "postgres" (the daas-0-postgres container) or "sqlite" (a file in data_path)
    db_type: str = "postgres"
    db_name: str = "mergedb"
    db_user: str = "postgres"
    db_pass: str = ""
    db_host: str = "127.0.0.1"
    db_port: int = 5432
    # Insert the sample objects and applications on startup (missing ones only)
    include_samples: bool = False
    # Folder of the sqlite file, relative to the data folder
    data_path: str = "db"
    # Print every SQL statement
    enable_echo: bool = False


@dataclass
class InstanceControllerConfig:
    """
    Config object for InstanceController. The SSH settings for instances
    are in [inst_ssh] (SshAdapterConfig).
    """

    # Run commands through the agent's message queue (true) or over SSH
    enable_message_queue: bool = True
    # How to detect that an instance is online: "queue" (RabbitMQ heartbeat) or "icmp" (ping)
    test_method_online_state: str = "queue"
