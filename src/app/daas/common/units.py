"""Sizes of memory and disk.

Everything the app stores and compares is in BYTES: `hw_memory` and `hw_disksize` of an object, the
limits of a user, the memory of the host. Numbers in other units only exist at the edges, where
they are converted with the names below:

- the API of a container (`memsize`, `disksize`): KiB (the frontend sends GiB times 1024 squared)
- the API of a virtual machine: `memsize` in MiB (what Proxmox takes); `disksize` in GiB or in bytes
- Docker takes bytes, Proxmox takes MiB for the memory and GiB for the disk
"""

KIB = 1024
MIB = 1024**2
GIB = 1024**3


def kib_to_bytes(kib: int) -> int:
    """A size of the container API"""
    return int(kib) * KIB


def mib_to_bytes(mib: int) -> int:
    """The memory of a virtual machine as the API (and Proxmox) gives it"""
    return int(mib) * MIB


def vm_disk_bytes(size: int | str) -> int:
    """The disk of a new virtual machine as the API gives it: GiB, or already bytes
    (automated tasks). Below one GiB a number cannot be a size in bytes."""
    value = int(size)
    return value * GIB if 0 < value < GIB else value


def vm_memory_mib(stored: int) -> int:
    """The memory of a virtual machine for Proxmox, from the stored size (bytes). A virtual
    machine made before the sizes were all bytes has its megabytes stored; below one MiB a
    number cannot be a size in bytes, so it is taken as MiB."""
    return int(stored // MIB) if stored >= MIB else int(stored)
