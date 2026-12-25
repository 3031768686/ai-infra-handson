#!/usr/bin/env bash
# 一键复现本仓库的 llama-bench 实验（P0）
# 用法：在仓库根目录执行  bash scripts/run_benchmarks.sh
# 需要：先编译 llama.cpp（见 README）并下载对应 GGUF 模型到 models/。
# 耗时：约 15~20 分钟（取决于板子性能）。
set -euo pipefail
cd "$(dirname "$0")/.."

BIN=./llama.cpp-master/build/bin/llama-bench
M05=./models/qwen2.5-0.5b-instruct-q4_k_m.gguf
M15=./models/qwen2.5-1.5b-instruct-q4_k_m.gguf
M3=./models/qwen2.5-3b-instruct-q4_k_m.gguf
mkdir -p results

echo "== 1. 基线（4T/8T）"
$BIN -m $M05 -p 256 -n 64 -t 4,8 -r 3 -o md | tee results/bench-0.5b-q4.md

echo "== 2. 线程数扫描 1/2/4/6/8"
$BIN -m $M05 -p 256 -n 64 -t 1,2,4,6,8 -r 3 -o md | tee results/bench-threads-0.5b-q4.md

echo "== 3. 绑核：4 大核 / 4 小核"
taskset -c 4-7 $BIN -m $M05 -p 256 -n 64 -t 4 -r 3 -o md | tee results/bench-bigcore-t4.md
taskset -c 0-3 $BIN -m $M05 -p 256 -n 64 -t 4 -r 3 -o md | tee results/bench-littlecore-t4.md

echo "== 4. 量化对比 Q8_0 / FP16（Q4_K_M 见基线）"
$BIN -m ./models/qwen2.5-0.5b-instruct-q8_0.gguf -p 256 -n 64 -t 4 -r 3 -o md | tee results/bench-quant-q8.md
$BIN -m ./models/qwen2.5-0.5b-instruct-fp16.gguf -p 256 -n 64 -t 4 -r 3 -o md | tee results/bench-quant-fp16.md

echo "== 5. 模型规模对比 1.5B / 3B"
$BIN -m $M15 -p 256 -n 64 -t 4,8 -r 3 -o md | tee results/bench-scale-1.5b-q4.md
$BIN -m $M3 -p 256 -n 64 -t 4 -r 2 -o md | tee results/bench-scale-3b-q4.md

echo "== 6. 上下文深度对速度的影响（0 / 512 / 2048）"
$BIN -m $M05 -p 64 -n 64 -d 0,512,2048 -t 4 -r 2 -o md | tee results/bench-depth-0.5b-q4.md

echo "== 全部完成，结果保存在 results/"
