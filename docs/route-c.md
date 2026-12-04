# 路线 C + shell：眼在 App，手在 shell

问题：能不能用原生 App 抓屏（MediaProjection），再用 shell uid 2000 注入？

**能，而且这是唯一能把端到端压到 30ms 以内的组合。** 两半必须分开，因为权限根本不重叠：

| 能力 | 谁有 | 为什么另一方拿不到 |
|---|---|---|
| MediaProjection 抓屏 | **只有 App** | 需要 App 自己申请 + 用户每次会话授权；shell 域没有这个 API |
| 低延迟触摸注入 | **shell 更好** | App 只能走无障碍 `dispatchGesture`；`INJECT_EVENTS` 是 shell/系统权限 |

## 1. 结构

```
┌──────────────── App（普通 uid）────────────────┐
│  MediaProjection → ImageReader → RGB 帧        │  10–20 ms
│  推理：NoCV / TFLite / NCNN                     │  5–30 ms
│  决策：Key 调度 / Catch 跟踪                    │  <1 ms
└───────────────────┬────────────────────────────┘
                    │ localhost socket / Binder
┌───────────────────▼────────────────────────────┐
│  shell 域（uid 2000）                          │
│  注入：uinput 虚拟触摸（1–5 ms）                 │  1–5 ms
└────────────────────────────────────────────────┘
```

这两半之间只传「动作」：`down(x,y)` / `move(x,y)` / `up()`，几十字节，走 unix socket 即可。

## 2. 延迟预算

| 段 | 量级 | 备注 |
|---|---|---|
| 抓屏（MediaProjection） | 10–20 ms | 落后 1–2 帧 |
| 推理 | 5–30 ms | 320 输入、量化模型；640 会到 50–150 ms |
| 决策 | <1 ms | 本仓库的 Python 实现实测 1.01 ms/帧（含渲染） |
| 跨进程传递 | <1 ms | unix socket |
| 注入（uinput） | 1–5 ms | `input` 命令是 30–100 ms，差一个数量级 |
| **合计** | **17–56 ms** | Key 的 ±25ms 窗口：勉强够，要靠提前量补偿 |

对比一下其他组合的天花板：adb `screencap` 单次 100ms 起，无论模型多快都救不回来。

## 3. 四种注入方式对比

| 方式 | 延迟 | 需要什么 | 可观测特征 |
|---|---|---|---|
| **uinput 虚拟设备** | 1–5 ms | shell/root 打开 `/dev/uinput` | 系统多一块触摸屏；VID/PID 与真机不符 |
| Shizuku Binder（injectInputEvent） | 2–10 ms | Shizuku 已激活 | 事件来源被标记 |
| 无障碍 `dispatchGesture` | 5–20 ms | 用户开启无障碍 | 手势由无障碍服务发出 |
| `input` 命令 | 30–100 ms | shell | 进程级开销，最慢 |

`native/uinput_touch.c` 实现的就是第一行：创建虚拟触摸屏，从 stdin 读
`d/m/u` 命令注入。**已在本机编译通过**（`gcc -O2 -Wall -Wextra`），
协议层 `rhythm/uinput.py` 已单测覆盖（12 个测试）。

## 4. 还差什么

App 那半边，这个环境做不了——没有 Android SDK/NDK：

```
app/
├── build.gradle.kts           minSdk 29, targetSdk 34
├── MainActivity.kt            申请 MediaProjection，把 VirtualDisplay 接进来
├── CaptureService.kt          ImageReader 取帧 → 转 RGB → 丢给推理线程
├── Inference.kt               NCNN / TFLite，320×240 输入
├── ShellBridge.kt             Runtime.exec("sh") 或 Shizuku newProcess，
│                              拉起 uinput_touch，写 d/m/u 命令
└── jniLibs/arm64-v8a/uinput_touch     ← 本仓库 native/ 编译产物
```

`ShellBridge` 有两种落地方式：

- **adb 常驻 shell**：`adb shell /data/local/tmp/uinput_touch`，App 通过 socket 连过去。
  简单，但 App 无法自己拉起，需要外部先连一次。
- **Shizuku**：App 通过 Shizuku API 起 UserService（跑在 shell 域），由它 fork 出
  `uinput_touch` 并持有管道。用户体验最好（不用每次 adb），代价是依赖 Shizuku。

## 5. 第 2 步：十分钟验证注入

不需要 App、不需要抓屏授权，先把「手」验一下。

**① 编译**（自己的电脑，装好 NDK）：

```bash
NDK=$HOME/Android/Sdk/ndk/26.1.10909125
CC=$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang
$CC -O2 -static -o uinput_touch native/uinput_touch.c
file uinput_touch          # 应显示 ARM aarch64
```

**② 推送并启动**：

```bash
adb push uinput_touch /data/local/tmp/
adb shell chmod 755 /data/local/tmp/uinput_touch
adb shell /data/local/tmp/uinput_touch -p 1080 2400
```

`-p 宽 高` 让你直接用像素坐标；不加就是设备的 0–32767 量程。
启动后 stderr 会打印 `device "lvc-touch" ready (pixel mode)`，**不要关掉这个会话**。

**③ 注入**（在同一个会话里敲）：

```
d 0 540 1200
u 0
```

屏幕应当有一根手指按下又抬起。`d` 是按下（slot 0），`u` 是抬起。

**④ 确认设备真的存在**：

```bash
adb shell getevent -lp | grep -i lvc
adb shell dumpsys input | grep -i lvc
```

**⑤ 量写入开销**（不是端到端，但能先排掉"慢得离谱"）：

```bash
time (for i in $(seq 1 100); do echo "d 0 540 1200"; echo "u 0"; done \
      | adb shell /data/local/tmp/uinput_touch -p 1080 2400 > /dev/null)
```

端到端延迟（写下到画面响应）只能靠外部手段：高速摄像，或者做一个会闪的白点，
用抓屏数帧。前者准，后者快。

**这一步能证伪的东西**：如果连 `d/u` 都没反应，问题不在推理或 App，而在
`/dev/uinput` 权限（shell 不在 uhid 组、或 SELinux 拒绝）——先 `adb shell id` 看
groups 里有没有 `3011(uhid)`，再看 `ls -lZ /dev/uinput`。

## 6. 顺序建议

1. ✅ 协议层（`uinput.py`）+ C 注入器（`native/uinput_touch.c`）——已完成、已编译
2. 把 `uinput_touch` 推到设备上，用 `adb shell` 起起来，验证「能点、延迟多少」
   —— 这一步不需要 App，也不需要抓屏
3. App 的抓屏 + 推理
4. 两边接起来，量端到端

第 2 步就能把「注入是否真的 1–5ms」这件事证实或证伪，成本最低，收益最大。

## 7. 必须知道的副作用

- 系统里会多出一个 `SOURCE_TOUCHSCREEN` 设备。正常手机只有一块触摸屏，
  枚举到两块本身就是异常信号。
- MediaProjection 每次会话都要用户点授权，状态栏会有投屏标识。
- 这两条都不是「技巧能绕过」的问题，是架构的固有特征。用它做什么、值不值得，
  自己判断。
