# AeroHand 七路舵机监测与回放

舵机电流显示为 0 时，怎么判断是设备返回了零，还是这次根本没读到数据？

这个 Python 工具为七路舵机分别记录电流、温度和读取状态。真实零值参与统计，缺失处断线。可以对照两次运行，检查某一路异常时，其他通道是否仍有记录。

| 模拟工况 | 时间与通道 | 回放结果 |
| --- | --- | --- |
| 单路数据丢失 | 38 s · ID 0 | 两组曲线同时断开 |
| 整帧温度丢失 | 81 s · B 组 | 温度断开，电流仍有读数 |
| 有效零值 | 2.1 s · ID 6 | 保留 0 mA，计入统计 |

**验证范围**　下方示例使用模拟输入。串口采集接口按上游 SDK 编写，尚未连接实物验证。离线演示无需安装 SDK 或第三方 Python 包。

## 快速演示

在仓库根目录运行以下命令。用浏览器打开生成的 `trial/replay.html`，切换通道，拖动时间轴对照上表。输出还包含模拟输入和 14 行通道统计。网页模板内置于 `aero.py`，生成的报告可单独离线打开。

```bash
python aero.py demo --out trial
python -m unittest -v
```

A、B 两组各 120 秒，每组 601 帧，包含七路舵机读数。为了展示曲线对照，程序将 B 组负载系数设为 A 组的 83%。该差异由程序设定，不能用于判断实际降温效果。

## 在 Windows 上复现

用 VS Code 打开项目目录。以下命令在终端运行，建议使用 Python 3.10 及以上版本。若系统仅识别 python，请把命令中的 py 改成 python。

```powershell
py -m unittest -v
py aero.py demo --out trial
py aero.py report trial/simulated_A.csv --out single
py aero.py report trial/simulated_A.csv trial/simulated_B.csv --out compare
```

打开 compare/replay.html 查看对照，compare/summary.csv 每组七行。A、B 按命令输入顺序标记。demo 生成可重复的两条 120 秒测试序列，每组 601 帧。每次重跑请选独立输出目录，程序会重写其中的演示数据或报告。报告已内嵌全部读数，分享前请检查数据许可。

## 接样机时

依赖外部 [lava-xa/aerohand_sdk](https://github.com/lava-xa/aerohand_sdk)，接口按 [d3e22ad 的 AeroHand 类](https://github.com/lava-xa/aerohand_sdk/blob/d3e22ad7fe813d70d7fa6b2383a2ac6313a9005a/src/aero_open_sdk/aero_hand.py) 核对。对应项目固件见 [aerohand_firmware](https://github.com/lava-xa/aerohand_firmware)。本目录只含记录器、分析、回放与测试。上游 SDK 和固件由各自维护者提供。

先按上游说明配置兼容的 Python 及 SDK 环境。在同一环境运行下面的命令，将 COM5 换成设备管理器中确认过的端口。请先关闭占用该端口的串口监视器。

```powershell
python -c "from aero_open_sdk.aero_hand import AeroHand"
python aero.py capture --port COM5 --frames 30 --hz 5 --csv check.csv
python aero.py report check.csv --out check
```

本程序只调用读电流、读温度和关闭连接的接口，不发送运动、校准或参数写入命令。先做短时静态采集，核对七路映射、有效位和读数。ID 0 不预设为拇指。上游默认波特率 921600。默认采集 300 帧，目标 5 Hz。采样率受串口耗时影响，不要把目标频率当作实测频率。脚本会按帧刷新 CSV，拒绝覆盖同名采集文件。Ctrl+C 可提前停止。若连接异常中止，可回放之前的完整帧。

这里没有样机测试结果。接入新固件前需核对返回格式。旧固件如果不提供有效位，上游可能返回数值占位，记录器无法判断其中哪些通道实际缺失。

## CSV 与统计口径

每帧按 ID 0 到 6 保存七行。保留完整的原始文件，避免用表格软件另存改变时间精度。读取时检查帧序、通道、时间和状态一致性，缺行或损坏将报错。

| 列 | 含义 |
|---|---|
| source | simulated 表示模拟输入，sdk 表示经 SDK 接口采集。报告拒绝混合两种来源。 |
| frame、id | 从 0 开始的帧号、通道号 |
| utc_start | 采集帧开始时电脑的 UTC 时间，模拟数据留空 |
| current_s、temperature_s | 两次查询分别完成时的单调时钟相对秒数，含通信耗时。二者并非同步采样。 |
| current_mA、temperature_C | SDK 直接返回的有符号毫安值、摄氏温度。缺失留空，零值保留。 |
| current_state、temperature_state | ok 有数值，missing 单路缺失，no_frame 该次查询整帧无有效返回（七路同时标记），invalid 格式异常 |

平均绝对电流取有效帧绝对值的算术平均，峰值绝对电流取其中最大值。温度峰值与首末温差只取有效温度，少于两个有效样本不计算温差。曲线保留电流正负号。缺失不补零、不插值。时间轴从各自采集开始计时，没有自动同步抓取动作。

## 做一次有意义的对照

记录每次的手体版本、固件、通道对应关系、起始温度、环境温度、负载、动作节拍、运行时长和异常。两组使用同一动作起点，并尽量仅改变一个因素。若手腕结构和材料同时变化，曲线只能反映两项合并后的差异。先检查有效帧覆盖，再解释差异。演示曲线与任何实物的温升、抓取成功率或保护阈值无关。

## 当前验证范围

开发中使用 AI 生成并检查 Python 与回放页面。测试使用模拟输入和替代串口对象，覆盖零值、负电流、掉线、异常帧和统计。界面逻辑用离线 Canvas 测试，完整 Windows 浏览器和真机串口仍需验证。

Linux 下使用 Python 3.12 运行 14 项单元测试，全部通过。重新生成的模拟 CSV、回放和汇总可由相同的随机种子复现。可核对 生成的 `trial/summary.csv` 中 ID 0 的记录。每组各有 601 帧，A 组电流和温度各有 576 个有效值，B 组电流有 576 个有效值，温度有 566 个。

回放文件中包含完整数据，可单独离线打开。请勿将实际采集文件或其回放页面提交到公开仓库。
