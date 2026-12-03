"""Network values that the hypervisor and the host's DHCP server must agree on."""

# One MAC prefix for the hypervisor (the machines' network cards) and dnsmasq (fixed addresses
# by MAC): both must match
MAC_PREFIX = "de:ad:be:ef:00"
