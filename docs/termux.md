# Termux 本地推理：能做和不能做

## 1. 先看一笔账

在这台机器（Qualcomm aarch64，8 核，和手机同款 CPU）上实测：

| 环节 | p50 | 折算上限 |
|---|---|---|
| 渲染一帧（320×240） | 0.04 ms | 26630 fps |
| 检测（颜色谓词） | 0.63 ms | 1578 fps |
| 检测（背景差分） | 0.86 ms | 1159 fps |
| **完整一帧**（渲染+检测+跟踪+调度） | **1.01 ms** | 987 fps |

计算只要 1ms/帧。而一颗 PERFECT 的窗口是 ±25ms，adb 抓屏一次是 100ms 起。

**结论：延迟预算全在通道上，不在算力上。** 所以「Termux 能不能本地推理」这个问题，
答案虽然是「能」，但它不解决真正的问题。

## 2. Termux 的身份限制

Termux 是普通应用（`untrusted_app` 域），不是 `shell`（uid 2000）：

| 能力 | Termux | 说明 |
|---|---|---|
| 跑 Python / 读自己目录 | ✅ | 无限制 |
| 抓其他 App 的屏幕 | ❌ | `screencap` 要 shell/root 或 MediaProjection |
| 向其他 App 注入点击 | ❌ | `input` 要 `INJECT_EVENTS`，app 域拿不到 |
| 读其他 App 数据 | ❌ | 沙箱 |

所以 Termux 只能当**大脑**，手和眼要另找。

## 3. 三条可行路线

| 路线 | 眼 | 手 | 帧率量级 | 适合 |
|---|---|---|---|---|
| A. Termux + 本机 adb | `adb exec-out screencap` | `adb shell input tap/swipe` | 3–8 Hz | **Catch**、慢速谱面 |
| B. Termux + Shizuku | 仍需 adb | `rish` 转发到 shell 域 | 5–15 Hz | Catch / 慢速 Key |
| C. 原生 App（MediaProjection + 无障碍） | 15–30 ms | `dispatchGesture` | 30–60 Hz | **Key 唯一可行** |

关键差别在「眼」：「手」用 adb 或 Shizuku 都能拿到 shell 域，但**屏幕捕获换不回来**——
MediaProjection 必须由 App 自己申请，Termux 里没有这条路。

## 4. 安装与跑起来

```bash
pkg update
pkg install python git

git clone https://github.com/lengqiu08/malody-autoplay-lab
cd malody-autoplay-lab

python scripts/bench_local.py            # 先看你的机器一帧要多久
python scripts/demo_rhythm.py            # 纯仿真，不需要任何权限
python scripts/demo_catch.py
```

纯 Python 标准库就够，不需要 numpy。想跑 YOLO 那套再往下看。

路线 A（本机 adb）：

```bash
pkg install android-tools
adb connect 127.0.0.1:5555               # 需先在开发者选项里开无线调试
adb shell screencap -p > /sdcard/s.png  # 先验证通道通不通
```

通了之后把 `rhythm/device.py` 的 `AdbSource` / `AdbInjector` 指过去即可。

## 5. 关于 ONNX Runtime（如果你还惦记 YOLO）

坏消息：官方 PyPI 没有 aarch64 Android 的 wheel，`pip install onnxruntime` 在 Termux 里
基本装不上。实际可行的顺序：

1. **先别用模型**。Malody 这类画面，纯 CV 就够——本仓库现在就是这套，1ms 一帧。
2. 非要上模型：转 TFLite（`tflite-runtime` 的 wheel 也比 onnxruntime 好找），
   或者转 NCNN/MNN 写个小命令行工具。
3. 输入尺寸压到 320，别上 640——手机上 640 的单帧推理通常是 50–150ms，
   这个量级在音游里等于没有。

## 6. 什么时候该放弃 Termux

只要目标模式对**时序**敏感（Key 的 ±25ms、需要精确连打的段），Termux 路线就不该继续。
反过来，Catch 这种「提前到位、容错半个接球手宽」的模式，3–8Hz 也能跑出可用的接球率
（仿真里 33ms 延迟接球率不变，就是因为落点可预测）。

一句话：**Termux 适合当 Catch 的大脑，不适合当 Key 的眼。**
