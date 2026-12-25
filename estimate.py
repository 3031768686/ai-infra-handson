#!/usr/bin/env python3
"""AI Infra 入门小实操：估算一次 Qwen2.5-0.5B 推理要多少显存、带宽和计算。

只用 Python 标准库，直接在开发板上运行：
    python3 estimate.py
    python3 estimate.py --ctx 4096 --bandwidth 20 --quant q4
"""
import argparse

# Qwen2.5-0.5B-Instruct 官方配置（来源：Hugging Face config.json）
CONFIG = {
    "hidden_size": 896,
    "intermediate_size": 4864,
    "num_hidden_layers": 24,
    "num_attention_heads": 14,
    "num_key_value_heads": 2,
    "head_dim": 64,
    "vocab_size": 151936,
    "tie_word_embeddings": True,
}

# 每种量化方案：每参数占用字节数（近似）
QUANT = {
    "fp16": 2.0,
    "q8": 1.0,
    "q4": 0.5,  # 实际 Q4_K_M 含少量额外开销，这里取理想值
}


def count_params(cfg):
    """按张量形状数出参数量（不含激活）。"""
    h, f = cfg["hidden_size"], cfg["intermediate_size"]
    layers = cfg["num_hidden_layers"]
    heads, kv_heads, d = (
        cfg["num_attention_heads"],
        cfg["num_key_value_heads"],
        cfg["head_dim"],
    )
    vocab = cfg["vocab_size"]

    embed = vocab * h
    lm_head = 0 if cfg["tie_word_embeddings"] else vocab * h

    per_layer = (
        heads * d * h        # q_proj
        + kv_heads * d * h   # k_proj
        + kv_heads * d * h   # v_proj
        + h * heads * d      # o_proj
        + f * h * 3          # gate_proj + up_proj + down_proj
        + 2 * h              # 两个 RMSNorm
    )
    return embed + lm_head + per_layer * layers


def kv_bytes_per_token(cfg, kv_dtype_bytes=2):
    """每个 token 的 KV cache：2(K,V) × 层数 × kv 头数 × head_dim × 字节数。"""
    return (
        2
        * cfg["num_hidden_layers"]
        * cfg["num_key_value_heads"]
        * cfg["head_dim"]
        * kv_dtype_bytes
    )


def main():
    parser = argparse.ArgumentParser(description="Qwen2.5-0.5B 推理资源估算")
    parser.add_argument("--ctx", type=int, default=2048, help="上下文长度（token）")
    parser.add_argument("--bandwidth", type=float, default=20.0, help="内存带宽（GB/s）")
    parser.add_argument("--peak-gflops", type=float, default=80.0, help="CPU 峰值算力（GFLOPS）")
    parser.add_argument("--quant", choices=QUANT, default="q4")
    args = parser.parse_args()

    params = count_params(CONFIG)
    kv_per_token = kv_bytes_per_token(CONFIG)
    kv_total = kv_per_token * args.ctx

    weight_bytes = params * QUANT[args.quant]
    # decode 每生成 1 个 token：读一遍权重 + 读一遍当前上下文的 KV cache
    bytes_per_token = weight_bytes + kv_total
    # decode 每 token 计算量约 2 × 参数量（一次乘加算 2 FLOPs）
    flops_per_token = 2 * params

    t_mem = bytes_per_token / (args.bandwidth * 1e9)      # 秒
    t_compute = flops_per_token / (args.peak_gflops * 1e9)  # 秒
    bottleneck = "内存带宽" if t_mem > t_compute else "计算能力"

    gb = 1e9
    print("=== Qwen2.5-0.5B-Instruct 估算 ===")
    print(f"参数量:              {params / 1e6:.1f} M ({params / 1e9:.3f} B)")
    print(f"量化方案:            {args.quant}")
    print(f"权重占用:            {weight_bytes / gb:.3f} GB")
    print(f"KV cache / token:    {kv_per_token / 1024:.1f} KB")
    print(f"上下文长度:          {args.ctx}")
    print(f"KV cache 总量:       {kv_total / (1024 ** 2):.1f} MB")
    print(f"总显存/内存占用:     {(weight_bytes + kv_total) / gb:.3f} GB")
    print()
    print("--- decode: 每生成 1 个 token ---")
    print(f"需读取字节:          {bytes_per_token / 1e6:.1f} MB")
    print(f"计算量:              {flops_per_token / 1e9:.2f} GFLOP")
    print(f"带宽下限耗时:        {t_mem * 1000:.2f} ms")
    print(f"算力下限耗时:        {t_compute * 1000:.2f} ms")
    print(f"理论瓶颈:            {bottleneck}")
    print(f"理论 tokens/s 上限:  {min(1 / t_mem, 1 / t_compute):.1f} tok/s (假设 {args.bandwidth} GB/s, {args.peak_gflops} GFLOPS)")
    print()
    print("提示：把 --bandwidth / --ctx / --quant 改成别的值，观察结论怎么变。")


if __name__ == "__main__":
    main()
