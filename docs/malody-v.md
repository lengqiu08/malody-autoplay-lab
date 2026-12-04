# Malody V 适配说明

Malody V 是 Unity 重写的下一代版本，和经典 Malody 不是同一套画面。**算法完全一样**，
差别只在三样静态参数和两类特殊音符上。

## 1. 需要重标的三样东西

| 参数 | 为什么变 | 现在怎么处理 |
|---|---|---|
| lane 分隔线 x | V 的轨道宽度、边框样式、Note Size 设置都不一样 | `scripts/calibrate.py` 从截图自动量 |
| 判定线 y | 布局不同 | 同上，自动量 |
| 音符与背景的亮度差 | 皮肤换了，主色/描边/背景图全变 | `AdaptiveDetector` 用背景差分，不依赖颜色 |

关键点：**不需要改代码，跑一遍标定就行**。`Field(lane_edges=..., judge_y=...)`
吃标定结果，检测端换成背景差分。

## 2. 标定流程

```bash
# ① 开场空场时抓一帧（音符还没下来），量分隔线与判定线
python scripts/calibrate.py --capture bridge --lanes 4 --out mv4k.json

# ② 量链路延迟（p50），填进 profile 的 lead_ms
python scripts/measure_latency.py --mode bridge --n 15
python scripts/calibrate.py --image shot.png --lanes 4 --lead 48 --out mv4k.json

# ③ 跑：开场先抓几帧空场学背景，再进主循环
python - <<'PY'
import json
from rhythm.calibrate import Profile
from rhythm.device import Bridge, BridgeSource, BridgeInjector, RealtimeRunner, fit_background

p = Profile.load("mv4k.json")
field = p.to_field()
src = BridgeSource(Bridge())
det = fit_background(field, src, frames=6)   # 开场几帧必须是空的
runner = RealtimeRunner(field, src, BridgeInjector(Bridge()), lead=p.lead_ms / 1000,
                        detector=det, warmup_frames=30)
print(runner.run(duration=60))
PY
```

`warmup_frames` 的作用：前 30 帧只用来让 `Tracker` 收敛下落速度，不发出点击。

## 3. 覆盖范围（重要）

| 模式 | 支持情况 |
|---|---|
| Key（4K/7K）单点音符 | ✅ 已覆盖，仿真验证 |
| Key 长条（hold） | ⚠️ 现在只按下一次，不会持续压住再抬起 |
| Slide / Catch / Ring / Pad | ❌ 不支持，检测模型和判定逻辑都不同 |
| 双押、密集 16 分 | ✅ 支持（每 lane 独立调度） |

长条要真正支持，需要给 `device.py` 的注入层加「按住—等待—抬起」，
并且判定要按「按住期间不断」来算。这是下一步，不是当前能力，写在这里是为了不让你踩坑。

## 4. 已知限制

1. **动态背景会误检**。背景差分的假设是「背景静止」。V 里有些皮肤背景会呼吸、有粒子，
   这类皮肤请把 `delta` 调高（默认 32），或者换静态背景的皮肤。
2. **判定光效**。打出 PERFECT 时判定线附近会爆光，那一瞬间差分出来的亮段可能是假的。
   这也是 `min_rows=3` 存在的原因——太矮的亮段当噪声丢掉。
3. **Note Size 改了要重标**。音符块变高/变矮会影响 `min_rows` 和边缘检测。
4. **帧率**。Unity 版通常 60 或 120fps 渲染，抓屏侧仍受限于通道（详见 `measure_latency`）。
   仿真数据：30fps 时序偏差 8.9ms，120fps 2.2ms；PERFECT 窗口 ±25ms 时都够用。

## 5. 为什么不是「给 Malody V 单独写一套」

单独写一套意味着每换一次皮肤/版本就要再写一套。而这三个参数本来就是**每台设备、
每个版本、每个皮肤都得量一次**的东西——把它们变成配置，比写死一套画面特征更耐用。
