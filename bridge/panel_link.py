"""The two ways to the panel: its USB cable, and Wi-Fi when no cable is connected. Both carry the same lines of text.

Over Wi-Fi everything is encrypted with a key only this PC and the panel know. The bridge makes the key and hands it to
the panel over the USB cable, once. The exact messages are described in panel/src/link.h.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import secrets
import socket
import struct
import threading
import time
from pathlib import Path

import serial
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from serial.tools import list_ports

BAUD = 921600
CH340K = (0x1A86, 0x7522)  # the USB serial chip on the Elecrow board
WIFI_PORT = 2950
CHUNK, TAG = 2048, 16
HERE = Path(__file__).resolve().parent
KEY_FILE, ADDRESS_FILE = HERE / "panel_key.txt", HERE / "panel_address.txt"


# ---------- the key ----------
def load_key_text() -> str:
    """The secret in panel_key.txt, made the first time. Browser panels on your network use it as it is."""
    if KEY_FILE.exists() and (text := KEY_FILE.read_text().strip()):
        return text
    text = secrets.token_urlsafe(32)
    KEY_FILE.write_text(text)
    return text


def shared_key() -> bytes:
    return hmac.new(load_key_text().encode(), b"sc-cockpit panel over wi-fi", hashlib.sha256).digest()


def key_id(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:8]


def derive(key: bytes, direction: bytes, bridge: bytes, panel: bytes) -> bytes:
    return hmac.new(key, direction + bridge + panel, hashlib.sha256).digest()


def nonce(count: int) -> bytes:
    return struct.pack(">IQ", 0, count)


# ---------- USB ----------
def find_port() -> str | None:
    for p in list_ports.comports():
        if (p.vid, p.pid) == CH340K:
            return p.device
    return None


def open_port(name: str) -> serial.Serial:
    """Open without touching DTR/RTS: on this board they are the reset and boot buttons."""
    port = serial.Serial()
    port.port, port.baudrate, port.timeout, port.write_timeout = name, BAUD, 0.2, 2
    port.dtr = port.rts = False
    port.open()
    return port


class UsbLink:
    kind = "USB"

    def __init__(self, name: str):
        self.name, self.port = name, open_port(name)
        self.port.write(b"\n")  # ends any half-sent line from last time

    def read(self) -> bytes:
        """What came in, or b"" after a moment without anything. OSError when the cable is pulled."""
        try:
            return self.port.read(self.port.in_waiting or 1)
        except (TypeError, AttributeError) as err:  # pyserial, when the port goes away under it
            raise OSError("unplugged") from err

    def write(self, data: bytes) -> None:
        self.port.write(data)

    def close(self) -> None:
        self.port.close()


# ---------- Wi-Fi ----------
class WifiLink:
    kind = "Wi-Fi"

    def __init__(self, address: str, key: bytes, port: int = WIFI_PORT):
        self.name, self.buf = address, b""
        self.sock = socket.create_connection((address, port), 2)
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock.settimeout(3)
            ours = os.urandom(16)
            self.sock.sendall(b"SCC1" + ours)
            reply = b""
            while len(reply) < 20:
                more = self.sock.recv(20 - len(reply))
                if not more:
                    raise ConnectionError("the panel hung up")
                reply += more
            if reply[:4] != b"SCP1":
                raise ConnectionError("not a panel")
            self.out, self.sent = AESGCM(derive(key, b"bridge>panel", ours, reply[4:])), 0
            self.into, self.got = AESGCM(derive(key, b"panel>bridge", ours, reply[4:])), 0
        except BaseException:
            self.sock.close()
            raise
        self.lock = threading.Lock()

    def read(self) -> bytes:
        while len(self.buf) < 2 or len(self.buf) < 2 + struct.unpack(">H", self.buf[:2])[0]:
            try:
                more = self.sock.recv(65536)
            except socket.timeout:
                return b""
            if not more:
                raise ConnectionError("the panel hung up")
            self.buf += more
        size = struct.unpack(">H", self.buf[:2])[0]
        frame, self.buf = self.buf[2:2 + size], self.buf[2 + size:]
        try:
            text = self.into.decrypt(nonce(self.got), frame, None)
        except InvalidTag:
            raise ConnectionError("the panel has another key: connect the USB cable once") from None
        self.got += 1
        return text

    def write(self, data: bytes) -> None:
        with self.lock:
            frames = b""
            for i in range(0, len(data), CHUNK):
                body = self.out.encrypt(nonce(self.sent), data[i:i + CHUNK], None)
                self.sent += 1
                frames += struct.pack(">H", len(body)) + body
            self.sock.sendall(frames)

    def close(self) -> None:
        self.sock.close()


def own_addresses() -> list[str]:
    try:
        found = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        found = []
    return [a for a in found if not ipaddress.ip_address(a).is_loopback] or [""]


def ask_around(key: bytes, wait: float = 1.0, port: int = WIFI_PORT, to: str = "255.255.255.255") -> str | None:
    """Call out on every network this PC is on. Only the panel with our key answers; returns its address."""
    ident = key_id(key).encode()
    socks = []
    for address in own_addresses():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind((address, 0))
            sock.sendto(b"SCCP?" + ident, (to, port))
            sock.settimeout(0.05)
            socks.append(sock)
        except OSError:
            sock.close()
    try:
        end = time.time() + wait
        while socks and time.time() < end:
            for sock in socks:
                try:
                    data, (address, _) = sock.recvfrom(64)
                except OSError:
                    continue
                if data == b"SCCP!" + ident:
                    return address
    finally:
        for sock in socks:
            sock.close()
    return None


def last_address() -> str | None:
    try:
        return str(ipaddress.ip_address(ADDRESS_FILE.read_text().strip()))
    except (OSError, ValueError):
        return None


def remember_address(address: str) -> None:
    if address and address != last_address():
        ADDRESS_FILE.write_text(address)


def find_wifi(key: bytes) -> WifiLink | None:
    """Connect to our panel over Wi-Fi: first by asking around, then at the address it had last time."""
    tried = set()
    for address in (ask_around(key), last_address()):
        if not address or address in tried:
            continue
        tried.add(address)
        try:
            link = WifiLink(address, key)
        except OSError:
            continue
        remember_address(address)
        return link
    return None
