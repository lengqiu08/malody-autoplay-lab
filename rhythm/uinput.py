"""uinput 触摸事件编码：shell uid 的「手」。

为什么不用 `input tap`：那是个 `app_process` 启动的 Java 命令，一次调用要
30–100ms。而走 uinput 是往一个虚拟输入设备写 24 字节的结构体，1–5ms。

本模块只做**编码**——把动作翻译成内核认识的 `input_event` 字节流。真正的写
`/dev/uinput` 需要一个能在 shell 域里跑的进程（见 `native/uinput_touch.c`），
因为 Termux 是普通应用 uid，打不开这个节点。

协议与时序（多指）：

    EV_ABS  ABS_MT_SLOT          slot
    EV_ABS  ABS_MT_TRACKING_ID   id       ← 新手指，id 必须唯一
    EV_ABS  ABS_MT_POSITION_X    x
    EV_ABS  ABS_MT_POSITION_Y    y
    EV_SYN  SYN_REPORT           0

抬手时把 TRACKING_ID 置 -1，再 SYN_REPORT。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

# 事件类型
EV_SYN = 0x0000
EV_KEY = 0x0001
EV_ABS = 0x0003

# 同步
SYN_REPORT = 0

# 绝对轴
ABS_MT_SLOT = 0x2F
ABS_MT_TOUCH_MAJOR = 0x30
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
ABS_MT_TRACKING_ID = 0x39

# 按键
BTN_TOUCH = 0x014A

# struct input_event（64 位）：timeval(8+8) + type(2) + code(2) + value(4) = 24 字节
EVENT_FORMAT = "=qqHHi"
EVENT_SIZE = struct.calcsize(EVENT_FORMAT)
assert EVENT_SIZE == 24, "input_event 结构体不是 24 字节，检查平台/格式"


def encode_event(ev_type: int, code: int, value: int, ts: tuple[int, int] = (0, 0)) -> bytes:
    """编码一个 input_event。

    ts 置 (0,0) 时由内核填时间戳——uinput 会补上真实时间，所以不用自己算。
    """
    return struct.pack(EVENT_FORMAT, ts[0], ts[1], ev_type, code, value)


def syn() -> bytes:
    return encode_event(EV_SYN, SYN_REPORT, 0)


def touch_down(slot: int, x: int, y: int, tracking_id: int) -> bytes:
    """一根手指按下：slot → tracking_id → x → y → SYN。"""
    return b"".join(
        [
            encode_event(EV_ABS, ABS_MT_SLOT, slot),
            encode_event(EV_ABS, ABS_MT_TRACKING_ID, tracking_id),
            encode_event(EV_ABS, ABS_MT_POSITION_X, x),
            encode_event(EV_ABS, ABS_MT_POSITION_Y, y),
            syn(),
        ]
    )


def touch_move(slot: int, x: int, y: int) -> bytes:
    """手指移动：只改坐标，不动 tracking_id。"""
    return b"".join(
        [
            encode_event(EV_ABS, ABS_MT_SLOT, slot),
            encode_event(EV_ABS, ABS_MT_POSITION_X, x),
            encode_event(EV_ABS, ABS_MT_POSITION_Y, y),
            syn(),
        ]
    )


def touch_up(slot: int) -> bytes:
    """抬手：tracking_id = -1。"""
    return b"".join(
        [
            encode_event(EV_ABS, ABS_MT_SLOT, slot),
            encode_event(EV_ABS, ABS_MT_TRACKING_ID, -1),
            syn(),
        ]
    )


@dataclass
class DeviceProfile:
    """虚拟触摸设备的能力描述。

    `bustype/vendor/product/version` 决定这个设备在 `/proc/bus/input/devices`
    里的身份。用 0 或厂商真实值都能跑，但两者在系统里长得不一样——这一点在
    做任何「像不像真触摸」的判断时都要先想清楚。
    """

    name: str = "lvc-touch"
    bustype: int = 0x0003  # BUS_USB
    vendor: int = 0x0001
    product: int = 0x0001
    version: int = 0x0100
    abs_x_max: int = 32767
    abs_y_max: int = 32767
    pressure_max: int = 255
    tracking_id_max: int = 65535

    def capabilities(self) -> list[tuple[int, int]]:
        """需要 UI_SET_*BIT 打开的能力位。"""
        return [
            (EV_KEY, BTN_TOUCH),
            (EV_ABS, ABS_MT_SLOT),
            (EV_ABS, ABS_MT_TRACKING_ID),
            (EV_ABS, ABS_MT_POSITION_X),
            (EV_ABS, ABS_MT_POSITION_Y),
            (EV_ABS, ABS_MT_TOUCH_MAJOR),
        ]


@dataclass
class TouchSession:
    """多指会话管理：分配 slot / tracking_id，保证序列合法。

    真机上最常见的翻车是 tracking_id 复用或 slot 没清，表现是「第一下有效、
    后面全乱」。这里用一个自增 id + slot 表把这两件事挡住。
    """

    max_slots: int = 2
    _next_id: int = 1
    _slots: dict[int, int] = field(default_factory=dict)  # slot -> tracking_id

    def down(self, x: int, y: int) -> bytes:
        slot = self._free_slot()
        if slot is None:
            raise RuntimeError("没有空闲 slot：先抬一根手指")
        tid = self._next_id
        self._next_id = self._next_id % 65535 + 1
        self._slots[slot] = tid
        return touch_down(slot, x, y, tid)

    def move(self, x: int, y: int, slot: int = 0) -> bytes:
        if slot not in self._slots:
            raise RuntimeError(f"slot {slot} 没有被按下")
        return touch_move(slot, x, y)

    def up(self, slot: int = 0) -> bytes:
        if slot not in self._slots:
            raise RuntimeError(f"slot {slot} 没有被按下")
        del self._slots[slot]
        return touch_up(slot)

    def _free_slot(self) -> int | None:
        for i in range(self.max_slots):
            if i not in self._slots:
                return i
        return None
