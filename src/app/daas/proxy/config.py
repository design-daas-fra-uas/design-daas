from dataclasses import dataclass


@dataclass(kw_only=True)
class ViewerConfig:
    """Config data for viewer"""

    guacd: str = "127.0.0.1:4822"
    """
    Connection to the Guacd proxy (the service container daas-0-guacd).
    """

    viewer_protocol: str = "https"
    """
    The viewer protocol (http or https); from the public URL of qweb.toml
    """

    viewer_host: str = "pve.cluster.local"
    """
    The viewer hostname or ip; from the public URL of qweb.toml
    """

    viewer_port: int = 443
    """
    The viewer port; from the public URL of qweb.toml
    """

    token_length: int = 32
    """
    Length of security token for the connection
    """

    observer_ms: int = 250
    """
    ResizeObserver timings
    """

    fetch_ms: int = 3000
    """
    fetch settings interval
    """

    check_ms: int = 1000
    """
    interval used for boot check
    """

    reconnect_min_ms: int = 250
    """
    Default reconnect delay
    """

    reconnect_default_ms: int = 1000
    """
    Viewer reconnect delay on error in ms
    """
    reconnect_delayed_ms: int = 10000
    """
    Viewer extended reconnect delay on error in ms
    """
    reconnect_max: int = 10
    """
    Maximum recionnects before extended delays
    """

    reconnect_enabled: int = 1
    """
    Use reconnect instead of reload where possible
    """
