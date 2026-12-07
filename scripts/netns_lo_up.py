"""Ativa a interface loopback dentro de um namespace de rede novo (sem depender de iproute2).
Uso: unshare -rn python3 scripts/netns_lo_up.py <comando...>
"""

import fcntl
import os
import socket
import struct
import sys

SIOCGIFFLAGS, SIOCSIFFLAGS, IFF_UP = 0x8913, 0x8914, 0x1
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
ifr = struct.pack("16sH", b"lo", 0)
flags = struct.unpack("16sH", fcntl.ioctl(s, SIOCGIFFLAGS, ifr))[1]
fcntl.ioctl(s, SIOCSIFFLAGS, struct.pack("16sH", b"lo", flags | IFF_UP))
s.close()
os.environ["ORAKION_OFFLINE_NS"] = "1"
os.execvp(sys.argv[1], sys.argv[1:])
