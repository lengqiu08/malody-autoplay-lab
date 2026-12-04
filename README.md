# malody-autoplay-lab

**下落式音游的自动打歌实验台**：检测音符 → 标定下落速度 → 预测命中时刻 → 按实测延迟提前按下。
面向 Malody / Malody V：Key 模式（4K-7K 点按）与 **Catch 模式（一维跟踪接球）**，坐标与判定线可配。

零依赖（纯标准库），全部测试与仿真开箱即跑。
Malody 与 Malody V 走同一套代码，换版本/换皮肤只需重跑一次标定——见 [docs/malody-v.md](docs/malody-v.md)。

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
| 轨道/判定线/皮肤（换版本时） | 从一张空场截图自动量，背景差分免调色 | `scripts/calibrate.py` |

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
python scripts/demo_rhythm.py               # Key：延迟 / 抖动 / 帧率 评级表
python scripts/demo_rhythm.py --lanes 7 --bpm 165
python scripts/demo_catch.py                # Catch：移动能力 / 延迟 接球率
python scripts/bench_local.py               # 计算预算：一帧要多久（Termux 可跑）
python scripts/run_catch_device.py --mode bridge --duration 30   # Catch 真机（需授权）
```

## 两种模式，两个瓶颈

| | Key（点按） | Catch（接球） |
|---|---|---|
| 瓶颈 | 延迟 + 抖动 | **横移速度** |
| 66ms 延迟 | 不做补偿掉到 50% | 接球率不受影响 |
| 结论 | 延迟可补偿，抖动不可 | 移动能力决定上限 |

Catch 的判据一行就能写完：`|Δx| / T ≤ v_max`。详见 [docs/catch.md](docs/catch.md)。

## 真机上跑：四步标定

顺序不能换。

```bash
# 1. 量延迟 → 得到 p50，填进 lead
python scripts/measure_latency.py --mode bridge --n 15     # 或 --mode adb

# 2. 标定轨道与判定线：开场空场时抓一帧，自动量
python scripts/calibrate.py --capture bridge --lanes 4 --lead 48 --out mv4k.json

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
├── chart.py      谱面模型（lane / t / tap·hold）+ 确定性生成器
├── render.py     渲染：音符下沿压到判定线 = 该按的时刻（支持换主题/自定义轨道边界）
├── detect.py     颜色谓词检测（自建靶场用）
├── adaptive.py   背景差分检测：换皮肤、换引擎都不用重调阈值
├── calibrate.py  从截图量 lane 分隔线 / 判定线，产出 profile.json
├── track.py      跨帧关联 + 下落速度标定
├── sched.py      判定窗口 + 调度（lead = 实测延迟）
├── sim.py        全链路仿真：渲染→检测→跟踪→调度→注入→判定
├── catch_mode.py Catch 模式：检测接球手与水果、跟踪落点、一维控制、接球判定
├── catch_runner.py Catch 真机主循环：抓一帧、拖一次（桥接手势一次性）
├── device.py     真机：抓屏 / 注入 / 实时主循环 / 背景学习
├── uinput.py     uinput 触摸事件编码（shell 域的「手」，协议层）
└── png.py        纯标准库 PNG 解码

native/
└── uinput_touch.c  虚拟触摸屏注入器（已编译验证，见 docs/route-c.md）
```

## 在 Termux 里跑？

可以，但要知道边界：计算一帧只要 **1ms**（实测，Qualcomm aarch64），
而 Termux 是普通应用 uid，**抓不到别人屏幕、也注入不了点击**。
所以它只能当大脑：Catch 配 adb/Shizuku 能跑（3-8Hz），Key 的 ±25ms 窗口则不可能。
详见 [docs/termux.md](docs/termux.md)。

想要 30ms 以内只有一条路：**眼在 App（MediaProjection），手在 shell（uinput）**。
协议层 `rhythm/uinput.py` 与 C 注入器 `native/uinput_touch.c` 已经在这里写完并编译验证，
只差 App 外壳（需要 Android SDK）。见 [docs/route-c.md](docs/route-c.md)。

## 现状与限制

- 仿真链路已被 51 个测试覆盖（含冷启动测速、lead 补偿、换皮肤检测、标定量取、Catch 移动能力、注入异常）。
- **真机部分没有实测数据**：开发机上的屏幕读取授权是关的（`SCREEN_MODE_OFF`），
  所以本仓库不含任何编造的真机延迟数字。
- **长条（hold）只按一次**，不会持续按住；Slide / Ring / Pad 模式不支持。
- Catch 支持**线性**曲线轨道（x(t) 一次拟合）；非线性轨迹与转盘/banana 未实现。
- Malody V 的动态背景会误检，判定光效可能产生假音符，调高 `delta` / `min_rows`。
- 判定窗口默认值不是 Malody 的官方数值，接之前自己量。

## 许可

MIT。
