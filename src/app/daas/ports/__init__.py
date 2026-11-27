"""Ports: the interfaces the services use to reach the outside world.

A port says WHAT is needed (for example "give this VM an address"), an adapter
says HOW (dnsmasq and iptables over ssh). Services depend on the port only,
so an adapter can be replaced or faked in a test without touching them.

All port methods are async. An adapter that has to call blocking code (ssh,
subprocess, a blocking SDK) hides that inside itself, so callers never block
the event loop that serves the desktop streams.
"""
