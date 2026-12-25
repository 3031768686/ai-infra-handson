# results/ 原始实验数据索引

所有数据均由 `llama-bench` / `llama-server` 在 RK3576 实测产生，Markdown 表格可直接阅读。

| 文件 | 实验 | 命令要点 |
|---|---|---|
| `bench-0.5b-q4.md` | 0.5B Q4_K_M 基线（4/8 线程） | `-p 256 -n 64 -t 4,8 -r 3` |
| `bench-threads-0.5b-q4.md` | 线程数扫描 1/2/4/6/8 | `-t 1,2,4,6,8 -r 3` |
| `bench-bigcore-t4.md` | 绑 4 大核（cpu4-7） | `taskset -c 4-7 ... -t 4 -r 3` |
| `bench-littlecore-t4.md` | 绑 4 小核（cpu0-3） | `taskset -c 0-3 ... -t 4 -r 3` |
| `bench-quant-q8.md` | 0.5B Q8_0 | `-t 4 -r 3` |
| `bench-quant-fp16.md` | 0.5B FP16 | `-t 4 -r 3` |
| `bench-depth-0.5b-q4.md` | 上下文深度 0/512/2048 | `-p 64 -n 64 -d 0,512,2048 -t 4 -r 2` |
| `bench-scale-1.5b-q4.md` | 1.5B Q4_K_M（4/8 线程） | `-p 256 -n 64 -t 4,8 -r 3` |
| `bench-scale-3b-q4.md` | 3B Q4_K_M（4 线程） | `-p 256 -n 64 -t 4 -r 2` |
| `serving.csv` | llama-server 压测明细 | `python3 scripts/serving_bench.py` |
| `serving-summary.md` | 压测汇总表 | 同上 |

> 所有数据存在 ±0.3~0.9 tok/s 运行间波动；同一配置多次运行取区间参考，避免只看单点。
