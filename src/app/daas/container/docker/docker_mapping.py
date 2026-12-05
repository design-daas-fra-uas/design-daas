"""Mapping of docker SDK objects to the info objects of the ContainerRuntime port."""

import ast
import json
from typing import Iterator

from app.daas.ports.container_runtime import ContainerInfo, ImageInfo


def read_build_log(build_log: Iterator) -> str:
    """The text of an image build log"""
    lines = []
    for log in build_log:
        if isinstance(log, (bytes, bytearray)):
            log_entry = json.loads(log.decode("utf-8"))
        else:
            log_sanitized = ast.literal_eval(log.__str__())
            # Convert the object to a properly formatted JSON string
            log_entry = json.loads(json.dumps(log_sanitized))

        if "stream" in log_entry:
            lines.append(log_entry["stream"])
        if "error" in log_entry:
            lines.append(log_entry["error"])
    return "\n".join(lines)


def image_infos(image) -> list[ImageInfo]:
    """One ImageInfo per tag of an image"""
    infos = []
    for tag in image.tags:
        name = tag.split(":")[0] if ":" in tag else tag
        infos.append(ImageInfo(name, image.attrs, tag))
    return infos


def container_info(cont, detailed: bool = False) -> ContainerInfo:
    """A ContainerInfo; detailed asks the runtime for statistics (slow: ~2 s)"""
    stats_raw = {}
    stats_cpu = {}
    stats_mem = {}
    stats_disk = {}
    stats_net = {}
    imginfo = ImageInfo(cont.name, cont.image.attrs, cont.image.tags)
    if detailed is True:
        stats_raw = cont.stats(stream=False)
        # Docker leaves out a section it has no data for, e.g. "networks"
        # for a container with --network host (daas-auth)
        stats_cpu = stats_raw.get("cpu_stats", {})
        stats_mem = stats_raw.get("memory_stats", {})
        stats_disk = stats_raw.get("blkio_stats", {})
        stats_net = stats_raw.get("networks", {})
    return ContainerInfo(
        cont.name,
        cont.id,
        cont.status,
        imginfo,
        stats_raw,
        stats_cpu,
        stats_mem,
        stats_disk,
        stats_net,
    )
