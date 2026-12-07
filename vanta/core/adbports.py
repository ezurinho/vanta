"""Known adb ports and the order they are probed, shared by live and setup."""
from __future__ import annotations

# MuMu's documented ports. Instance 0 is usually 16384 and each further
# instance adds 32, but a taken port moves by one. This is a search list,
# never a default: every entry is tried and the device state decides.
MUMU_ADB_BASE_PORT = 16384
MUMU_ADB_PORT_STEP = 32
MUMU_ADB_INSTANCES = 12
MUMU_ADB_LEGACY_PORTS = (7555,)
MUMU_ADB_PORT_OFFSETS = (0, 1)
MUMU_PROBE_TIMEOUT = 0.04

# BlueStacks 5 writes the live port to bluestacks.conf. These are only the
# fallbacks for a config that cannot be read yet.
BLUESTACKS_PORTS = (5555, 5556, 5565, 5575, 5585, 5595, 5554)

# LDPlayer 9 accepts both loopback TCP and emulator serials. Both spellings
# are probed instead of assuming one.
LDPLAYER_TCP_PORTS = (5555, 5557, 5559, 5561)
LDPLAYER_EMULATOR_SERIALS = ("emulator-5554", "emulator-5556",
                             "emulator-5558", "emulator-5560")


def port_serials(ports, host: str = "127.0.0.1") -> list[str]:
    """Loopback adb serials for a port list, in order, without duplicates."""
    out: list[str] = []
    for port in ports:
        serial = "%s:%d" % (host, int(port))
        if serial not in out:
            out.append(serial)
    return out


def mumu_ports() -> list[int]:
    """The documented MuMu port list, in the order worth probing."""
    ports: list[int] = []
    for index in range(MUMU_ADB_INSTANCES):
        base = MUMU_ADB_BASE_PORT + index * MUMU_ADB_PORT_STEP
        for offset in MUMU_ADB_PORT_OFFSETS:
            port = base + offset
            if port not in ports:
                ports.append(port)
    for port in MUMU_ADB_LEGACY_PORTS:
        if port not in ports:
            ports.append(port)
    return ports


def mumu_serials(host: str = "127.0.0.1") -> list[str]:
    return port_serials(mumu_ports(), host)
