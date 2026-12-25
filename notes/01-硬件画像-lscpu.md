# 学习笔记 01：硬件画像 — lscpu 输出解读

> 采集时间：2026-12-25
> 采集命令：`lscpu`
> 设备：DshanPi A1（Rockchip RK3576），Armbian / Ubuntu 24.04，内核 6.1.115

## 一句话结论

RK3576 是 **4×Cortex-A72 大核（最高 2.208 GHz）+ 4×Cortex-A53 小核（最高 2.016 GHz）** 的 ARM64 八核处理器；**不支持 dotprod / i8mm 等新版 INT8 SIMD 指令**，这对 llama.cpp 在 CPU 上做量化推理的效率有影响。

---

## 原始输出（核心部分）

```text
Architecture:             aarch64
  CPU op-mode(s):         32-bit, 64-bit
  Byte Order:             Little Endian
CPU(s):                   8
  On-line CPU(s) list:    0-7
Vendor ID:                ARM
  Model name:             Cortex-A53
    Model:                4
    Thread(s) per core:   1
    Core(s) per socket:   4
    Socket(s):            1
    Stepping:             r0p4
    CPU(s) scaling MHz:   20%
    CPU max MHz:          2016.0000
    CPU min MHz:          408.0000
    BogoMIPS:             48.00
    Flags:                fp asimd evtstrm aes pmull sha1 sha2 crc32 cpuid
  Model name:             Cortex-A72
    Model:                0
    Thread(s) per core:   1
    Core(s) per socket:   4
    Socket(s):            1
    Stepping:             r1p0
    CPU(s) scaling MHz:   80%
    CPU max MHz:          2208.0000
    CPU min MHz:          408.0000
    BogoMIPS:             48.00
    Flags:                fp asimd evtstrm aes pmull sha1 sha2 crc32 cpuid
Vulnerabilities:
  Gather data sampling:   Not affected
  ...
  Spectre v1:             Mitigation; __user pointer sanitization
  Spectre v2:             Mitigation; CSV2, BHB
  ...
```

---

## 逐字段解释

### 平台与架构

| 字段 | 值 | 含义 |
|---|---|---|
| Architecture | aarch64 | 64 位 ARM 架构（ARMv8-A 系列） |
| CPU op-mode(s) | 32-bit, 64-bit | 既支持 32 位也能跑 64 位程序（实际系统是纯 64 位） |
| Byte Order | Little Endian | 小端字节序：低位字节存在低地址（x86/ARM 都是小端） |
| CPU(s) | 8 | 逻辑 CPU 数 = 8 个核（没有超线程，1 核 = 1 逻辑 CPU） |
| On-line CPU(s) list | 0-7 | 当前在线的 CPU 编号为 cpu0 ~ cpu7，全部在线 |
| Vendor ID | ARM | CPU 厂商是 ARM（指内核架构 IP 来自 ARM 公司） |

### 两组核心（big.LITTLE 架构）

lscpu 按"核心型号"分组打印，所以出现两段：先 4 个 A53，再 4 个 A72。

| 字段 | Cortex-A53 段 | Cortex-A72 段 | 含义 |
|---|---|---|---|
| Model name | Cortex-A53 | Cortex-A72 | 核心型号。A53 = **能效核（小核）**，A72 = **性能核（大核）** |
| Model | 4 | 0 | 芯片内部用于区分核心的标识值（来自 MIDR，正常忽略，看名字即可） |
| Thread(s) per core | 1 | 1 | 每核 1 个线程，没有 SMT/超线程；1 核 = 1 线程 |
| Core(s) per socket | 4 | 4 | 这一组有 4 个核 → 4 小核 + 4 大核 = 8 核 |
| Socket(s) | 1 | 1 | 物理"插座"数（ARM SoC 没有多路，固定 1） |
| Stepping | r0p4 | r1p0 | 核心的修订版本（revision）：r0p4 = r0 大修订第 4 小修订；r1p0 = r1 大修订第 0 小修订 |
| CPU(s) scaling MHz | 20% | 80% | **采样瞬间**这一组核当前的频率占最高频率的百分比（动态变化，不是固定性能；空闲时小核更低） |
| CPU max MHz | 2016 | 2208 | 该组核的最高频率 2.016 GHz / 2.208 GHz（cpufreq 调频上限） |
| CPU min MHz | 408 | 408 | 最低频率 408 MHz（空闲降频省电） |
| BogoMIPS | 48.00 | 48.00 | 内核启动时的忙循环校准值，**不能用来比较性能**，可忽略 |
| Flags | fp asimd evtstrm aes pmull sha1 sha2 crc32 cpuid | 同左 | 支持的指令集特性，见下 |

### Flags 逐项

| Flag | 含义 | 与 AI Infra 的关系 |
|---|---|---|
| fp | 硬件浮点单元（FPU） | 必选，所有推理计算都靠它 |
| asimd | ARM NEON SIMD（128 位向量指令） | 关键：llama.cpp 靠 NEON 做矩阵乘向量加速 |
| aes / pmull / sha1 / sha2 / crc32 | 硬件加解密/哈希/校验指令 | 主要影响 TLS/校验，与推理无关 |
| evtstrm / cpuid | 内核杂项特性 | 无关 |

**重点：Flags 里没有 `dotprod`、`i8mm`、`fp16`（半精度 SIMD）。**

- `dotprod`（ARMv8.2 的 SDOT/UDOT）是 8 位点积累加指令，量化模型（Q4/Q8）用它可以把 MAC 吞吐翻几倍；RK3588 的 A76、手机上新一代核都有
- 这块板子的 A72/A53 属于 ARMv8.0，**没有 dotprod**，所以 llama.cpp 的 Q4 矩阵乘无法用专门的 INT8 点积指令，只能用 NEON 普通指令凑 → 这也是实测效率只有约 69% 的原因之一（面试可讲）

### Vulnerabilities（安全漏洞与缓解）

- 列出的都是内核检测到的 CPU 安全漏洞（Speculative execution 等）
- `Not affected` = 芯片不受影响
- `Spectre v1: Mitigation; __user pointer sanitization`、`Spectre v2: Mitigation; CSV2, BHB` = 受影响但内核已开启缓解措施
- 缓解措施对推理性能的影响一般较小，不必深究（但知道它存在）

---

## 对 AI Infra 的推论（为什么要看这些）

1. **核拓扑决定线程数**：4 大核 + 4 小核。推理时用 `-t 4` 刚好占满 4 个 A72；开 `-t 8` 会把工作分给 A53，**A53 是顺序执行、性能比 A72 弱很多**，静态调度（block 分块）下快线程要等慢线程，加上内存带宽争夺，decode 反而更慢（实测 16.55 → 10.78 tok/s）。后续可用 `taskset` 绑核验证。
2. **频率差异只是表象**：A53 2.016 GHz vs A72 2.208 GHz，频率只差 9%，但 IPC 差 2~3 倍（A72 乱序、后端更宽）。所以不能按频率比判断性能。
3. **没有 dotprod/i8mm**：老架构会限制量化推理上限，解释了为什么实测离理论带宽下限有差距。若要在同类 ARM 板子上更快，优先选带 dotprod 的 A76+ 核。
4. **内存有限**：7.7 GB 内存 → 只能装 0.5B~3B 的 Q4 模型（后续用 estimate.py 算）。

---

## 复习自测

- 为什么 `lscpu` 里出现两段？怎么看出谁是大小核？
- `scaling MHz: 20%` 是性能指标吗？为什么不能直接拿来比？
- Flags 里的 `asimd` 是什么？如果没有它会怎样？
- 为什么少了 `dotprod` 会影响量化推理？RK3588 有它吗？
- 为什么 8 线程 decode 反而比 4 线程慢？用这段硬件信息解释。

## 后续实验线索

- `taskset -c 0-3`（或其他），先确认哪几个 CPU 编号是大核：
  ```bash
  for c in /sys/devices/system/cpu/cpu*/cpufreq/cpuinfo_max_freq; do echo -n "$c: "; cat $c; done
  ```
- 用 `taskset` 绑 4 大核 / 4 小核 / 混跑，对比 llama-bench 的 tg 速度，验证"小核拖后腿"

---

# 补充 01-B：内存容量、核心编号、加速器设备

> 采集命令：`free -h`、遍历 `cpufreq/cpuinfo_max_freq`、`ls /sys/class/devfreq/`

## 原始输出

```text
$ free -h
               total        used        free      shared  buff/cache   available
Mem:           7.7Gi       1.7Gi       4.8Gi       127Mi       1.5Gi       6.1Gi
Swap:          3.9Gi          0B       3.9Gi

$ for c in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/cpuinfo_max_freq; do echo -n "$c: "; cat $c; done
cpu0: 2016000
cpu1: 2016000
cpu2: 2016000
cpu3: 2016000
cpu4: 2208000
cpu5: 2208000
cpu6: 2208000
cpu7: 2208000

$ ls /sys/class/devfreq/
27700000.npu  27800000.gpu  27d00000.vop  dmc
```

## free -h 逐字段

| 字段 | 值 | 含义 |
|---|---|---|
| total | 7.7 GiB | 物理内存总量（标称 8GB，保留少量给固件/GPU 等） |
| used | 1.7 GiB | 当前进程实际占用（如桌面、Trae 远程服务等） |
| free | 4.8 GiB | 完全没被使用的内存 |
| shared | 127 MiB | 共享内存（tmpfs、shm 等） |
| buff/cache | 1.5 GiB | 页缓存，**可随时回收**，不算真正被占掉 |
| **available** | **6.1 GiB** | **还能给新程序用的真实可用内存（最关键）** |
| Swap total | 3.9 GiB | 交换分区（磁盘上模拟的内存，慢几十倍） |
| Swap used | 0B | 当前没用到 swap |

**为什么会扣掉 7.7 里的一些？** 内核、固件保留、GPU/NPU 预留等都会占掉一点，所以标称 8GB 实际显示 7.7GiB。

**对推理的推论**：模型能否跑，看的是 **available（6.1 GiB）**，而不是 free。权重 + KV cache 必须能放进 available，否则要么 OOM，要么被换到 swap（速度直接崩）。所以：
- Q4 0.5B（0.5GB）→ 轻松
- Q4 1.5B（~1GB）→ 轻松
- Q4 3B（~2GB）→ 可以
- Q4 7B/8B（~4.5~5GB + KV）→ 很紧张，可能只剩 1GB 余量，且速度慢
- 更大的模型 → 装不下

## 核心编号与大小核（确认结果）

| CPU 编号 | 最大频率 | 归属 |
|---|---|---|
| cpu0 ~ cpu3 | 2016000 kHz = **2.016 GHz** | Cortex-A53 **小核** |
| cpu4 ~ cpu7 | 2208000 kHz = **2.208 GHz** | Cortex-A72 **大核** |

说明：
- 文件单位是 **kHz**，2016000 kHz = 2016 MHz。
- Linux 通常把第一簇核心编号为低号（0-3），这里低号正好是 A53 小核簇，高号 4-7 是 A72 大核。
- 所以绑核实验要用：`taskset -c 4-7`（只跑大核）、`taskset -c 0-3`（只跑小核）、默认不绑（8 核都会用）。

## devfreq 设备

`/sys/class/devfreq/` 下每个目录代表一个支持**动态调频**（DVFS）的硬件模块，里面能看当前频率/最高频率/频率调节器：

| 设备 | 含义 | 说明 |
|---|---|---|
| `27700000.npu` | NPU（神经网络加速器），地址基址 0x27700000 | 当前 governor=`rknpu_ondemand`，cur_freq=950000000 Hz（950 MHz）；**但系统没有 /dev/rknpu 节点、也没装 RKNN 运行时**，所以目前还不能直接调用，P2 需先验证 |
| `27800000.gpu` | GPU（图形处理器） | RK3576 的 Mali GPU，调频用；llama.cpp 纯 CPU，不用它 |
| `27d00000.vop` | VOP（Video Output Processor，显示输出） | 显示/屏幕相关，与推理无关 |
| `dmc` | DMC（Dynamic Memory Controller，内存控制器） | **决定内存频率/带宽**，对 decode 速度最关键；可以读它的 `cur_freq` / `available_frequencies` 了解更多 |

## 补充命令（想看更多可以自己敲）

```bash
# NPU / GPU / 内存控制器当前频率与可用频率
for d in npu gpu dmc; do echo "== $d"; cat /sys/class/devfreq/*$d*/cur_freq 2>/dev/null; cat /sys/class/devfreq/*$d*/available_frequencies 2>/dev/null; done

# 内存控制器 dmc 的调频策略/上限
cat /sys/class/devfreq/dmc/governor
cat /sys/class/devfreq/dmc/max_freq
```

## 复习自测

- `free` 和 `available` 的区别？为什么判断能不能跑模型要看 available？
- 为什么 swap 开了但 inference 反而怕用到 swap？
- 哪个 CPU 编号是大核？`taskset -c 4-7` 是什么意思？
- `/sys/class/devfreq/dmc` 和你的内存带宽实测有什么关系？
- 为什么有 NPU 节点却还不能跑 NPU 推理？（缺设备节点 + 运行时 + 模型转换工具链）
