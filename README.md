# RK3576 AI Infra 入门实操：边缘设备 LLM 推理性能分析与服务化

用一块 **DshanPi A1（Rockchip RK3576）** 开发板 + [llama.cpp](https://github.com/ggml-org/llama.cpp)，按《深入理解 AI Infra》第 1 章的方法论完成一次完整闭环：

> **实测硬件上限 → 第一性原理估算 → 实测 → 偏差归因 → 对照实验 → 服务化压测**

全部数据均在板子上真实测得，原始输出保存在 `results/`，关键结论在 [`REPORT.md`](REPORT.md)。

---

## 硬件平台

- **设备**：DshanPi A1（RK3576），Armbian / Ubuntu 24.04，kernel 6.1.115
- **CPU**：8 核 big.LITTLE — 4×Cortex-A72 @ 2.208 GHz（大核 cpu4-7）+ 4×Cortex-A53 @ 2.016 GHz（小核 cpu0-3）；无 `dotprod`/`i8mm` 指令
- **内存**：7.7 GiB total，可用 ~6.1 GiB
- **实测内存带宽**（自写 C/OpenMP Triad 测试，384MB 工作集）：
  1T 9.87 / 2T 10.09 / **4T 10.65** / 8T 12.24 GB/s
- **NPU/GPU**：仅有 devfreq 节点，无 `/dev/rknpu` 与 RKNN 运行时，暂不可用于推理

## 核心结果一览

| 实验 | 关键数字 |
|---|---|
| 理论估算（Qwen2.5-0.5B Q4_K_M，463MiB，4T 带宽 10.65GB/s） | 理论上限 **21.94 tok/s**，实测 4T tg **15.70~16.55 tok/s**，效率 **~72-75%** |
| 偏差归因 | 朴素估算 45 tok/s 高估 2 倍的主因：真实参数 630M（非 494M，lm_head 未共享）+ Q4_K_M 实际 0.77 B/参数 |
| 线程扫描 | 1/2/4/6/8 线程 tg = 5.95 / 11.13 / **15.70** / 14.08 / 10.64；**4 线程（大核）最优** |
| 绑核 | 大核 4T tg 13.90；小核 4T tg 11.02（为大核 79%）；8T tg ≈ 小核 4T → 小核 straggler |
| 量化对比 | Q4_K_M 463MiB tg 15.70 / Q8_0 639MiB tg 15.51（但 **prefill 67.78 反超 Q4 的 28.07**）/ FP16 1.17GiB tg 6.22 |
| 上下文深度 | d=0/512/2048 → tg 14.61 / 11.93 / 8.76；KV 只增 5% 但掉速 40% |
| 模型规模 | 0.5B→1.5B→3B：tg 15.70 → 5.81 → 3.00；效率 72% → 61% → 59% |
| 服务化 | np=1 串行吞吐 ~15 tok/s 且延迟随并发线性涨；np=4 连续批处理并发 4 吞吐 **18.04 tok/s (+20~27%)**，延迟 ~7s；`-nocb` 回落 14.37、p95 8.90 |

详细分析见 [`REPORT.md`](REPORT.md)，逐项学习笔记见 `notes/`。

---

## 仓库结构

```
ai-infra-handson/
├── README.md                 # 本文件
├── REPORT.md                 # 完整实验报告（数据、分析、结论、复现、面试提纲）
├── 简历项目路线.md            # 面向简历/实习的完整项目路线（P0~P4 规划）
├── estimate.py               # 理论估算脚本（权重/KV/decode 带宽与算力下限）
├── bw.c                      # 内存带宽测试（OpenMP Triad）
├── scripts/
│   ├── run_benchmarks.sh     # 一键复现全部 llama-bench 对照实验
│   └── serving_bench.py      # llama-server 并发压测脚本
├── results/                  # 所有原始实验输出（md/csv）
│   ├── bench-0.5b-q4.md
│   ├── bench-threads-0.5b-q4.md
│   ├── bench-bigcore-t4.md
│   ├── bench-littlecore-t4.md
│   ├── bench-quant-q8.md
│   ├── bench-quant-fp16.md
│   ├── bench-depth-0.5b-q4.md
│   ├── bench-scale-1.5b-q4.md
│   ├── bench-scale-3b-q4.md
│   ├── serving.csv
│   └── serving-summary.md
└── notes/                    # 学习笔记（复习用）
    ├── 01-硬件画像-lscpu.md
    ├── 02-偏差归因.md
    ├── 03-线程与绑核实验.md
    ├── 04-量化与规模实验.md
    └── 05-服务化压测.md
```

> 未纳入 git（`.gitignore`）：`models/`（模型权重，~6GB）、`llama.cpp-master/`（源码与编译产物）、`llama.cpp.zip`、`bw` 二进制。复现时按下方步骤自行下载/编译。

---

## 快速开始（复现）

```bash
# 0) 依赖：gcc/cmake/make/python3（板子已具备）

# 1) 编译 llama.cpp（下载源码解压到 llama.cpp-master/）
cd llama.cpp-master
cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF
cmake --build build -j8 --target llama-cli llama-bench llama-server
cd ..

# 2) 下载模型（ModelScope 镜像，约 6GB）
mkdir -p models && cd models
curl -O https://www.modelscope.cn/models/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/master/qwen2.5-0.5b-instruct-q4_k_m.gguf
curl -O https://www.modelscope.cn/models/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/master/qwen2.5-0.5b-instruct-q8_0.gguf
curl -O https://www.modelscope.cn/models/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/master/qwen2.5-0.5b-instruct-fp16.gguf
curl -O https://www.modelscope.cn/models/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/master/qwen2.5-1.5b-instruct-q4_k_m.gguf
curl -O https://www.modelscope.cn/models/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/master/qwen2.5-3b-instruct-q4_k_m.gguf
cd ..

# 3) 实测带宽
gcc -O3 -fopenmp bw.c -o bw && ./bw

# 4) 理论估算
python3 estimate.py --bandwidth 10.65

# 5) 跑全部 llama-bench 对照实验（约 15~20 分钟）
bash scripts/run_benchmarks.sh

# 6) 服务化并发压测（约 2 分钟，占用 9000 端口）
python3 scripts/serving_bench.py
```

---

## 阅读顺序建议（学习路径）

1. `notes/01-硬件画像-lscpu.md` — 先认识 CPU 拓扑、内存、加速器设备
2. `notes/02-偏差归因.md` — 理解"估算 45 → 修正 21.94 → 实测 15.96"的完整推导
3. `notes/03-线程与绑核实验.md` — 理解 big.LITTLE 与 8 线程掉速原因
4. `notes/04-量化与规模实验.md` — 量化/上下文/规模三组对照
5. `notes/05-服务化压测.md` — 并发、连续批处理、吞吐-延迟权衡
6. `REPORT.md` — 汇总报告 + 面试问答提纲
7. `简历项目路线.md` — 后续可扩展的方向（NPU、端边云、资源隔离、上游 PR 等）

---

## 参考

- 《深入理解 AI Infra：量化分析与系统设计》 https://github.com/bojieli/ai-infra-book
- llama.cpp https://github.com/ggml-org/llama.cpp
- 本地参考书稿路径：`/home/a30317/projects/ai-infra-book-main`
