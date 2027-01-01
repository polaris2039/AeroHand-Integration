# AeroHand · 七路舵机监测与回放

用 Python 记录七路舵机的电流和温度，生成一份能离线打开的交互式报告。每个读数都带有读取状态。收到 0 mA 就画在零线上，没读到就把曲线断开。

![B 组模拟数据，ID 0 在 36 至 41 秒缺失电流和温度，80 至 82 秒仅缺失温度](docs/replay.svg)

图里是同一台舵机的两段**模拟记录**。第 38 秒，只有 ID 0 的电流和温度都没读到。第 81 秒，七路温度一起中断，ID 0 的电流仍有 **430.1 mA**。如果把空值都补成零，回放时就会多出一次并不存在的降温。

## 跑一次回放

在仓库根目录运行。离线演示只用 Python 标准库，建议 Python 3.10 或更高版本。Windows 上也可以把 `python` 换成 `py`。

```bash
python aero.py demo --out trial
```

用浏览器打开 `trial/replay.html`，选 ID 0，拖动时间轴，查看上图两个时间段的 B 组曲线。再切到 ID 6，第 2 秒有一个有效的 0 mA，统计时会保留它。

两组模拟数据各 120 秒、601 帧。打开 `trial/summary.csv`，B 组 ID 0 应有 576 个有效电流值、566 个有效温度值。为了方便对照，程序把 B 组负载系数设为 A 组的 83%。两组温差来自这个模拟设定，不能据此评价实物散热。

## 对照两次运行

```bash
python aero.py report trial/simulated_A.csv trial/simulated_B.csv --out compare
```

只传一个 CSV 就能看单次回放。传两个文件时按输入顺序标为 A、B，各自从采集起点开始计时。程序不会自动对齐抓取动作。每次请用新目录，避免覆盖旧报告。

做温升对照时，先核对两组的有效帧数、通道映射和动作起点，再比较起始温度、环境温度、负载和动作节拍。手腕结构和材料如果一起换了，单靠这两条曲线无法分清各自的影响。

<details>
<summary>接入样机的步骤与限制</summary>

串口接口尚未在样机上验证。先按上游 [aerohand_sdk](https://github.com/lava-xa/aerohand_sdk) 配置环境，关闭占用串口的程序，把 COM5 换成设备实际端口。

```powershell
python -c "from aero_open_sdk.aero_hand import AeroHand"
python aero.py capture --port COM5 --frames 30 --hz 5 --csv check.csv
python aero.py report check.csv --out check
```

脚本只读取电流和温度，不发送运动或校准命令。先静态采 30 帧，核对 ID 和手指的对应关系，不预设 ID 0 对应拇指。旧固件若用数值占位且不提供有效位，记录器无法识别这类缺失。

上游默认波特率为 921600。采集默认 300 帧，目标频率 5 Hz，实际间隔取决于通信耗时。CSV 逐帧刷新，拒绝覆盖同名采集文件。按 Ctrl+C 可提前结束。报告内嵌全部读数，请把实测文件和报告留在本地。

</details>

<details>
<summary>CSV 字段和统计方法</summary>

每帧七行，按 ID 0 至 6 排列。缺行或状态冲突会报错。请保留原始 CSV 的时间精度。

| 字段 | 说明 |
| --- | --- |
| `source` | `simulated` 为模拟输入，`sdk` 为 SDK 采集，两者不能混合对照 |
| `frame`、`id` | 从 0 开始的帧号与通道号 |
| `utc_start` | 本帧开始时电脑的 UTC 时间，模拟数据留空 |
| `current_s`、`temperature_s` | 两次查询各自结束时的相对秒数，含通信耗时 |
| `current_mA`、`temperature_C` | 有符号电流与温度，缺失留空 |
| `current_state`、`temperature_state` | `ok` 有效，`missing` 单路缺失，`no_frame` 整帧无返回，`invalid` 格式异常 |

电流曲线保留正负号，均值和峰值取有效样本的绝对值计算。温差用末次有效温度减去首次有效温度，少于两个有效样本时留空。缺失处不插值。

</details>

## 代码与验证

[记录器和回放页面](aero.py) · [测试用例](test_aero.py) · [图中两段记录](docs/replay.svg)

串口调用参考上游 [AeroHand 类](https://github.com/lava-xa/aerohand_sdk/blob/d3e22ad7fe813d70d7fa6b2383a2ac6313a9005a/src/aero_open_sdk/aero_hand.py)。[ESP32 固件](https://github.com/lava-xa/aerohand_firmware) 由上游项目维护，本仓库不包含固件。

Python 代码和回放页面由 AI 辅助编写。Linux、Python 3.12 下运行 `python -m unittest -v`，14 项测试通过。测试使用模拟数据和串口替身，未验证真机串口及 Windows 浏览器兼容性。
