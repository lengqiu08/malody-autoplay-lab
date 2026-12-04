"""App 桥接客户端：接收 MediaProjection 的帧，发回触摸命令。

协议见 android/app/src/main/java/com/lvc/rhythm/BridgeServer.kt：

    帧：b"LVC1" + u32 宽 + u32 高 + u32 长度 + RGBA 像素
    命令：文本行，"T x y" 点击 / "S x1 y1 x2 y2 ms" 滑动

坐标是**采集帧**的坐标（屏幕的 1/3），App 侧负责换算回屏幕。
"""

from __future__ import annotations

import socket
import struct


class NetBridge:
    MAGIC = b"LVC1"

    def __init__(self, host: str = "127.0.0.1", port: int = 9527, timeout: float = 5.0) -> None:
        self.addr = (host, port)
        self.timeout = timeout
        self.sock: socket.socket | None = None

    def connect(self) -> None:
        s = socket.create_connection(self.addr, timeout=self.timeout)
        s.settimeout(max(1.0, self.timeout))
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = s

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def _recv_exact(self, n: int) -> bytes:
        assert self.sock is not None, "先 connect()"
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("App 端断开了连接")
            buf += chunk
        return bytes(buf)

    def read_frame(self) -> tuple[int, int, bytes]:
        head = self._recv_exact(16)
        magic, w, h, size = struct.unpack("<4sIII", head)
        if magic != self.MAGIC:
            raise ValueError(f"帧头不对：{magic!r}")
        rgba = self._recv_exact(size)
        return w, h, rgba

    def send(self, line: str) -> None:
        assert self.sock is not None, "先 connect()"
        self.sock.sendall((line.rstrip("\n") + "\n").encode())

    # 高层动作，坐标用采集帧空间
    def tap(self, x: float, y: float) -> None:
        self.send(f"T {int(x)} {int(y)}")

    def swipe(self, x1: float, y1: float, x2: float, y2: float, ms: int = 40) -> None:
        self.send(f"S {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(ms)}")


def rgba_to_rgb(data: bytes) -> bytes:
    """丢掉 alpha 通道，转成检测器要的 RGB。"""
    out = bytearray(len(data) // 4 * 3)
    for i in range(0, len(data), 4):
        j = (i // 4) * 3
        out[j] = data[i]
        out[j + 1] = data[i + 1]
        out[j + 2] = data[i + 2]
    return bytes(out)


class NetSource:
    """给 CatchRunner / 检测器用的帧源。"""

    name = "net"

    def __init__(self, bridge: NetBridge) -> None:
        self.bridge = bridge
        self.last_width = 0
        self.last_height = 0

    def read(self):
        from rhythm.device import Frame

        w, h, rgba = self.bridge.read_frame()
        self.last_width, self.last_height = w, h
        return Frame(w, h, rgba_to_rgb(rgba), None)
