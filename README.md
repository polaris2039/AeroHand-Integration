# AeroHand · 腱驱灵巧手联调

给手指加传感器，手背里要留出插头和弯线的位置。接上以后，还得分清一次尖峰和持续接触。这里把装配检查、单路触觉判断和七路舵机记录分开做，方便逐项排查。

[触觉判断](touch/contact_gate.h) · [ESP32 串口示例](touch/touch.ino) · [舵机记录与回放](aero.py)

## 手背里要留多大空间

![从新版 PCB 的 STEP 提取的板框、孔位与排针投影](docs/pcb.svg)

新版 PCB 的 STEP 里有 27 个实体。板框外接矩形约 40.72 × 42.97 mm。图里橙色的 10 个排针实体上下合计约 11.50 mm，板面上方约占 8.50 mm。只量板框，容易漏掉插头这一层。

这份 STEP 的板层只有约 0.028 mm，不能拿它当实际板厚。装配时要从固定柱顶面量到手背内壁，扣掉实际板厚，再对照插头插到底后的高度和线束转弯空间。现在缺少这组实测净空，单凭这张图还不能决定是换矮插头还是改壳。

## 一次尖峰会不会触发停指

[contact_gate.h](touch/contact_gate.h) 接收单路 12 位读数和毫秒时间戳。按压时读数应升高。上电后先空载采 32 点，极差超过 40 就报错。随后取最近三点的中值，减去空载均值。

| 输入 | 输出 |
| --- | --- |
| 连续 3 个滤波值比零点高至少 120 | 进入接触状态，锁存禁止继续闭合的请求 |
| 连续 3 个滤波值回到零点以上 60 以内 | 接触解除，禁止闭合的请求仍保留 |
| 距上次采样超过 30 ms，或读数到达量程两端 | 进入故障状态，保持禁止闭合 |

阈值用的是 ADC 计数，尚未按传感器标定。单个尖峰过不了中值滤波。接触解除后也不会自动恢复闭合，需要卸载后发大写 `R` 重新校零。

用 C++11 在电脑上跑 [测试](test_touch.cpp)，不需要开发板。

```bash
g++ -std=c++11 -Wall -Wextra test_touch.cpp -o test_touch
./test_touch
```

测试序列在第 235 ms 进入接触状态。这是合成输入的时间戳，不能当作实物停指延迟。

<details>
<summary>ESP32 串口示例与接入边界</summary>

[touch.ino](touch/touch.ino) 是独立的 Arduino 示例，默认每 5 ms 生成一个模拟值，通过 115200 波特率串口输出。先插入一次尖峰，再持续按压并松开。观察最后两列，松开后应看到 `clear,1`。只有明确板型、模拟前端的电压范围和 ADC 引脚后，才应定义 `TOUCH_ADC_PIN`。

示例只输出状态，不给舵机发命令。当前在桌面验证了判断逻辑，尚未在 ESP32 上编译烧录，也未把它并入手体控制循环。触觉和下方的 SDK 记录使用不同的数据通路，没有同步时钟。

</details>

## 电流为零，还是根本没读到

```bash
python aero.py demo --out trial
python -m unittest -v
```

用浏览器打开 `trial/replay.html`，选 ID 0。演示只用 Python 标准库。A、B 两组各 120 秒、601 帧，B 组的模拟负载系数设为 A 组的 83%。

![模拟记录中单路丢失和整帧温度丢失的差别](docs/replay.svg)

B 组第 38 秒，ID 0 的电流和温度一起缺失。第 81 秒，七路温度都没返回，ID 0 的电流仍有 430.1 mA。切到 ID 6，第 2 秒的 0 mA 是有效读数。缺失留空，零值计入统计。

<details>
<summary>通过上游 SDK 采集和对照两次运行</summary>

按 [aerohand_sdk](https://github.com/lava-xa/aerohand_sdk) 安装依赖，关闭串口监视器，把 COM5 换成实际端口。以下命令在 SDK 环境中运行。

```powershell
python aero.py capture --port COM5 --frames 30 --hz 5 --csv check.csv
python aero.py report check.csv --out check
python aero.py report trial/simulated_A.csv trial/simulated_B.csv --out compare
```

`capture` 仅读取电流和温度，逐帧刷新 CSV，拒绝覆盖同名采集文件。5 Hz 是目标频率。电流和温度分两次查询，时间戳分别取返回时刻。每帧按 ID 0 到 6 保存七行。先核对通道与手指的映射，旧固件若用数字占位且不提供有效位，记录器无法识别这类缺失。

`report` 接受一份或两份同来源的 CSV。两次运行都从各自采集起点计时。比较温升前先对齐动作起点，核对负载、节拍、环境温度和起始温度。电流曲线保留符号，汇总取绝对值的均值与峰值。温差用最后一次有效温度减第一次。报告内嵌全部读数，重复运行会更新输出目录。

</details>

## 来源和验证

手体基于 AeroHand。串口接口依据上游 [AeroHand 类](https://github.com/lava-xa/aerohand_sdk/blob/d3e22ad7fe813d70d7fa6b2383a2ac6313a9005a/src/aero_open_sdk/aero_hand.py) 编写，[原控制固件](https://github.com/lava-xa/aerohand_firmware) 由上游维护。PCB 图来自项目模型。触觉示例和记录工具是另写的，开发与测试有 AI 辅助。

Linux 上通过 14 项 [Python 测试](test_aero.py) 和 C++ 断言测试。SDK 采集用替身对象验证，尚无真机串口、触觉力值或抓取性能结论。
