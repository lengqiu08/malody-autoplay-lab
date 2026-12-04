# malody-autoplay-lab

**下落式音游的自动打歌实验台**：检测音符 → 标定下落速度 → 预测命中时刻 → 按实测延迟提前按下。
面向 Malody / Malody V 这类 4K-7K 模式，坐标与判定线可配，也适用于任何「音符从上方落到判定线」的游戏。

零依赖（纯标准库），全部测试与仿真开箱即跑。

> **边界**：只在本地/离线跑。Malody 有在线成绩，自动打歌在那里算作弊，上传会封号——
> 别传。本仓库不碰网络、不写分数、不做任何反检测。

## 它解决的两个未知量

音游不是「跟住目标」，是「在正确的那一帧按下」。整条链路卡在两个你不知道的数上：

```
看见音符 ──→ 它在什么时刻命中？ ──→ 该在什么时候按？
                ↑ 下落速度未知              ↑ 链路延迟未知
```

| 未知量 | 怎么解决 | 代码 |
|---|---|---|
| 下落速度（游戏里的「速度」滑条） | 同一音符的帧间位移取中位数，几帧内收敛 | `rhythm/track.py` |
| 链路延迟（抓屏+检测+注入） | 实测 p50，填进 `lead` 提前量 | `scripts/measure_latency.py` |

## 结论（4K / 143 BPM / 75 音符）

| 延迟 | 做提前量补偿 | 不补偿 |
|---|---|---|
| 16 ms | 100% (75 PERFECT) | 99.5% |
| 33 ms | 100% (75 PERFECT) | 80.0%（全 GREAT） |
| 66 ms | 100% (75 PERFECT) | 50.0%（全 GOOD） |

同样 66ms 差 50 个百分点。**只要延迟是稳定的，它就是可以被前馈掉的常量**——
这和射击完全不同（射击的反馈环吃相位，延迟超过 3 帧直接发散）。

真正补不掉的是抖动：

| 抖动 | 准确率 |
|---|---|
| 10 ms | 99.7% |
| 20 ms | 95.1% |
| 35 ms | 86.7% |

所以选设备看「稳」，不是看「快」。

## 快速开始

```bash
git clone https://github.com/lengqiu08/malody-autoplay-lab
cd malody-autoplay-lab

python -m unittest discover -s tests -t .   # 17 个测试，零依赖
python scripts/demo_rhythm.py               # 延迟 / 抖动 / 帧率 评级表
python scripts/demo_rhythm.py --lanes 7 --bpm 165
```

## 真机上跑：四步标定

顺序不能换。

```bash
# 1. 量延迟 → 得到 p50，填进 lead
python scripts/measure_latency.py --mode bridge --n 15     # 或 --mode adb

# 2. 标定轨道：屏幕上四条轨道的 x 边界 + 判定线 y（填 Field）
# 3. 下落速度不用填，Tracker 自动估；等 tracker.calibrated 为真再输出
# 4. 判定窗口按目标游戏实测值填 Windows（默认 ±25/50/80/110ms 只是量级参考）
```

```python
from rhythm.device import Bridge, BridgeSource, BridgeInjector, RealtimeRunner
from rhythm.render import Field

field = Field(lanes=4, judge_y=208)          # 按你的屏幕标定
bridge = Bridge()
runner = RealtimeRunner(
    field,
    BridgeSource(bridge),
    BridgeInjector(bridge),
    lead=0.048,                              # ← 第 1 步测到的 p50
    warmup_frames=30,                        # 等测速收敛
)
print(runner.run(duration=60))
```

真机验证先对着 `web/malody4k.html`（自建 4K 靶场，同样的 143 BPM 谱面与配色）跑——
靶场里你能拿到真值，游戏里不能。

## 结构

```
rhythm/
├── chart.py    谱面模型（lane / t / tap·hold）+ 确定性生成器
├── render.py   渲染：音符下沿压到判定线 = 该按的时刻
├── detect.py   逐 lane 切竖直亮段，输出下沿 y
├── track.py    跨帧关联 + 下落速度标定
├── sched.py    判定窗口 + 调度（lead = 实测延迟）
├── sim.py      全链路仿真：渲染→检测→跟踪→调度→注入→判定
├── device.py   真机：抓屏 / 注入 / 实时主循环
└── png.py      纯标准库 PNG 解码
```

## 现状与限制

- 仿真链路已被 17 个测试覆盖（含冷启动测速、lead 补偿、注入异常）。
- **真机部分没有实测数据**：开发机上的屏幕读取授权是关的（`SCREEN_MODE_OFF`），
  所以本仓库不含任何编造的真机延迟数字。
- Malody V 是 Unity 重写版，画面元素不同，`detect._is_note_pixel` 的阈值与 lane 边界要重新标一次。
- 判定窗口默认值不是 Malody 的官方数值，接之前自己量。

## 许可

MIT。
