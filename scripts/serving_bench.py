#!/usr/bin/env python3
"""轻量 llama-server 压测脚本（仅用 Python 标准库）。

测量：
- -np 1（串行槽位）与 -np 4（并行槽位）在并发 1/2/4 下的吞吐、单请求延迟
- 输出 results/serving.csv 与 results/serving-summary.md

用法（在仓库根目录）：
    python3 scripts/serving_bench.py
"""
import csv
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "llama.cpp-master/build/bin/llama-server"
MODEL = ROOT / "models/qwen2.5-0.5b-instruct-q4_k_m.gguf"
PORT = 9000
HOST = "127.0.0.1"
PROMPT = "用一句话解释什么是 AI Infra。"
N_PREDICT = 32
THREADS = 4


def wait_ready(proc, timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            raise RuntimeError("llama-server 提前退出")
        try:
            with urllib.request.urlopen(f"http://{HOST}:{PORT}/health", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError("llama-server 启动超时")


def start_server(extra):
    cmd = [
        str(BIN), "-m", str(MODEL), "-t", str(THREADS),
        "-c", "2048", "--host", HOST, "--port", str(PORT),
    ] + extra
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def one_request(_):
    body = json.dumps({
        "prompt": PROMPT,
        "n_predict": N_PREDICT,
        "temperature": 0.0,
        "stream": False,
    }).encode()
    req = urllib.request.Request(
        f"http://{HOST}:{PORT}/completion", data=body,
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.loads(r.read().decode())
    latency = time.time() - t0
    timings = data.get("timings") or {}
    return {
        "latency_s": latency,
        "prompt_ms": timings.get("prompt_ms"),
        "predicted_n": timings.get("predicted_n", data.get("tokens_predicted")),
        "predicted_per_second": timings.get("predicted_per_second"),
        "prompt_per_second": timings.get("prompt_per_second"),
    }


def run_scenario(label, extra, concurrency, rounds=1):
    proc = start_server(extra)
    try:
        wait_ready(proc)
        # 预热一次，避免首次请求的额外开销
        one_request(0)
        rows = []
        for _ in range(rounds):
            t0 = time.time()
            with ThreadPoolExecutor(max_workers=concurrency) as ex:
                results = list(ex.map(one_request, range(concurrency)))
            elapsed = time.time() - t0
            total_tokens = sum(r["predicted_n"] or 0 for r in results)
            for i, r in enumerate(results):
                rows.append({
                    "scenario": label,
                    "concurrency": concurrency,
                    "request": i,
                    "latency_s": round(r["latency_s"], 3),
                    "prompt_ms": round(r["prompt_ms"], 2) if r["prompt_ms"] else "",
                    "predicted_n": r["predicted_n"],
                    "predicted_per_second": round(r["predicted_per_second"], 2) if r["predicted_per_second"] else "",
                    "total_elapsed_s": round(elapsed, 3),
                    "system_throughput_tok_s": round(total_tokens / elapsed, 2),
                })
        return rows
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        time.sleep(1.0)


def main():
    scenarios = [
        ("np1_serial", ["-np", "1"], [1, 2, 4]),
        ("np4_nocb", ["-np", "4", "-nocb"], [4]),
        ("np4_batching", ["-np", "4"], [1, 2, 4]),
    ]
    all_rows = []
    for label, extra, concs in scenarios:
        for c in concs:
            print(f"[run] {label} concurrency={c} ...", flush=True)
            all_rows.extend(run_scenario(label, extra, c))

    results_dir = ROOT / "results"
    results_dir.mkdir(exist_ok=True)
    csv_path = results_dir / "serving.csv"
    fields = ["scenario", "concurrency", "request", "latency_s", "prompt_ms",
              "predicted_n", "predicted_per_second", "total_elapsed_s",
              "system_throughput_tok_s"]
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(all_rows)

    # 汇总表
    summary = {}
    for r in all_rows:
        key = (r["scenario"], r["concurrency"])
        summary.setdefault(key, []).append(r)

    lines = ["# llama-server 压测汇总", "",
             f"模型: Qwen2.5-0.5B-Instruct Q4_K_M，线程: {THREADS}，ctx: 2048，"
             f"prompt: {PROMPT}，n_predict: {N_PREDICT}", "",
             "| 场景 | 并发 | 平均延迟(s) | p95延迟(s) | 系统吞吐(tok/s) | 单请求decode(tok/s) |",
             "|---|---:|---:|---:|---:|---:|"]
    for (scenario, c), rows in sorted(summary.items()):
        lat = [r["latency_s"] for r in rows]
        p95 = sorted(lat)[max(0, int(len(lat) * 0.95) - 1)]
        thr = rows[0]["system_throughput_tok_s"]
        per_req = [r["predicted_per_second"] for r in rows if r["predicted_per_second"] != ""]
        per = round(statistics.mean(per_req), 2) if per_req else ""
        lines.append(f"| {scenario} | {c} | {statistics.mean(lat):.2f} | {p95:.2f} | {thr} | {per} |")
    md = "\n".join(lines) + "\n"
    (results_dir / "serving-summary.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
