#!/usr/bin/env python3
"""
Extract real BF16 GEMM operand slices (A, B, partial-sum C) from Qwen3-8B
by running a genuine BF16 prefill forward pass through layers 0..5 on GPU/CPU.

Each extracted slice has K=64 (divisible by 8, 16, 32, 64) so downstream
quantizers can slice [:, :K] cleanly for TF32(8), FP16/BF16(16),
MXFP8/6/INT8/UINT8(32), and MXFP4/NVFP4/HiF4(64).
"""

import argparse
import json
import math
import os
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from safetensors import safe_open

MODEL_DIR = Path(
    "/home/songxy/.cache/huggingface/hub/models--Qwen--Qwen3-8B/snapshots/"
    "b968826d9c46dd6066d109eabc6255188de91218"
)
OUT_DIR = Path("/home/songxy/workspace/DP-Puzzel/test/testdata_arch/data/qwen3_8b_raw")


class SafetensorsLoader:
    def __init__(self, model_dir: Path):
        self.model_dir = model_dir
        with open(model_dir / "model.safetensors.index.json", "r") as f:
            self.weight_map = json.load(f)["weight_map"]
        self._handles = {}

    def get(self, key: str, device: torch.device) -> torch.Tensor:
        fname = self.weight_map[key]
        if fname not in self._handles:
            self._handles[fname] = safe_open(
                str(self.model_dir / fname), framework="pt", device="cpu"
            )
        return self._handles[fname].get_tensor(key).to(device=device, dtype=torch.bfloat16)

    def close(self):
        self._handles.clear()


def rms_norm(x: torch.Tensor, weight: torch.Tensor, eps: float) -> torch.Tensor:
    x_f32 = x.float()
    var = x_f32.pow(2).mean(dim=-1, keepdim=True)
    y = x_f32 * torch.rsqrt(var + eps)
    return (y * weight.float()).to(torch.bfloat16)


def build_rope_cache(seq_len: int, head_dim: int, theta: float, device: torch.device):
    inv_freq = 1.0 / (theta ** (torch.arange(0, head_dim, 2, device=device, dtype=torch.float32) / head_dim))
    t = torch.arange(seq_len, device=device, dtype=torch.float32)
    freqs = torch.outer(t, inv_freq)
    emb = torch.cat([freqs, freqs], dim=-1)
    return emb.cos().to(torch.bfloat16), emb.sin().to(torch.bfloat16)


def apply_rope(x: torch.Tensor, cos: torch.Tensor, sin: torch.Tensor) -> torch.Tensor:
    # x: [B, H, S, D], cos/sin: [S, D]
    half = x.shape[-1] // 2
    x1, x2 = x[..., :half], x[..., half:]
    rot = torch.cat([-x2, x1], dim=-1)
    return (x * cos.unsqueeze(0).unsqueeze(0)) + (rot * sin.unsqueeze(0).unsqueeze(0))


def sample_gemm_slices(
    X: torch.Tensor,
    W: torch.Tensor,
    n_samples: int,
    k_slice: int,
    rng: np.random.Generator,
    tag_id: int,
    nonzero_c: bool = False,
):
    """
    X: [S, K_full] bf16
    W: [N_full, K_full] bf16
    Returns A_bf16_u16 [n, k_slice], B_bf16_u16 [n, k_slice], C_fp32 [n], tags [n].
    When nonzero_c=True, samples start at k0 >= k_slice and always populate C_fp32
    with the real preceding partial sum dot(X[r, :k0], W[c, :k0]).
    """
    X_cpu = X.detach().cpu()
    W_cpu = W.detach().cpu()
    S, K_full = X_cpu.shape
    N_full = W_cpu.shape[0]
    n_blocks = K_full // k_slice

    rows = rng.integers(0, S, size=n_samples)
    cols = rng.integers(0, N_full, size=n_samples)
    if nonzero_c:
        assert n_blocks >= 2, f"Need K_full >= 2 * k_slice for nonzero_c (got K_full={K_full}, k_slice={k_slice})"
        k_blocks = rng.integers(1, n_blocks, size=n_samples)
    else:
        k_blocks = rng.integers(0, n_blocks, size=n_samples)

    A_list = torch.empty((n_samples, k_slice), dtype=torch.bfloat16)
    B_list = torch.empty((n_samples, k_slice), dtype=torch.bfloat16)
    C_list = np.zeros(n_samples, dtype=np.float32)

    X_f32 = X_cpu.float()
    W_f32 = W_cpu.float()

    for i in range(n_samples):
        r = int(rows[i])
        c = int(cols[i])
        k0 = int(k_blocks[i]) * k_slice
        A_list[i] = X_cpu[r, k0 : k0 + k_slice]
        B_list[i] = W_cpu[c, k0 : k0 + k_slice]
        if nonzero_c:
            C_list[i] = float(torch.dot(X_f32[r, :k0], W_f32[c, :k0]).item())
        elif (i & 1) == 1 and k0 > 0:
            # Legacy precision-dataset mode: half real partial-sum C, half 0.0
            C_list[i] = float(torch.dot(X_f32[r, :k0], W_f32[c, :k0]).item())

    A_u16 = A_list.view(torch.uint16).numpy().copy()
    B_u16 = B_list.view(torch.uint16).numpy().copy()
    tags = np.full(n_samples, tag_id, dtype=np.uint8)
    return A_u16, B_u16, C_list, tags


def main():
    parser = argparse.ArgumentParser(description="Extract real BF16 GEMM slices from Qwen3-8B.")
    parser.add_argument("--k-slice", type=int, default=64, help="K length per extracted slice (default: 64)")
    parser.add_argument("--total-samples", type=int, default=10000, help="Total samples across the 5 GEMMs")
    parser.add_argument("--seed", type=int, default=20261201, help="Deterministic RNG seed")
    parser.add_argument("--out-npz", type=Path, default=OUT_DIR / "qwen3_8b_bf16_pool.npz")
    parser.add_argument("--out-meta", type=Path, default=OUT_DIR / "qwen3_8b_meta.json")
    parser.add_argument("--shuffle", action="store_true", help="Deterministically shuffle samples across GEMMs")
    parser.add_argument("--round-robin", action="store_true", help="Interleave the 5 GEMMs round-robin (G0,G1,G2,G3,G4,...)")
    parser.add_argument("--nonzero-c", action="store_true", help="Start at k0 >= k_slice and populate real non-zero partial-sum C for all samples")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    args.out_npz.parent.mkdir(parents=True, exist_ok=True)
    with open(MODEL_DIR / "config.json", "r") as f:
        cfg = json.load(f)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[extract_qwen3] Running on {device}, model={MODEL_DIR}, k_slice={args.k_slice}, total={args.total_samples}")

    # Deterministic realistic token sequence (128 tokens from Qwen3 vocab: prose/code/math IDs)
    # Using fixed valid token IDs in [100, 100000] seeded deterministically + BOS token
    rng = np.random.default_rng(args.seed)
    token_ids = np.concatenate([
        np.array([cfg.get("bos_token_id", 151643)], dtype=np.int64),
        rng.integers(200, 80000, size=127, dtype=np.int64),
    ])
    input_ids = torch.from_numpy(token_ids).unsqueeze(0).to(device)  # [1, 128]
    S = input_ids.shape[1]

    n_heads = cfg["num_attention_heads"]
    n_kv_heads = cfg["num_key_value_heads"]
    head_dim = cfg["head_dim"]
    eps = cfg["rms_norm_eps"]
    rope_theta = cfg["rope_theta"]
    kv_repeat = n_heads // n_kv_heads

    loader = SafetensorsLoader(MODEL_DIR)
    cos, sin = build_rope_cache(S, head_dim, rope_theta, device)

    with torch.no_grad():
        embed = loader.get("model.embed_tokens.weight", device)
        h = F.embedding(input_ids, embed)  # [1, S, 4096] bf16
        del embed
        torch.cuda.empty_cache()

        captured = {}
        # Run layers 0..5 (6 layers) to reach realistic deep hidden-state & outlier distributions
        target_layers = 6
        for layer_idx in range(target_layers):
            prefix = f"model.layers.{layer_idx}"
            ln1_w = loader.get(f"{prefix}.input_layernorm.weight", device)
            q_w = loader.get(f"{prefix}.self_attn.q_proj.weight", device)
            k_w = loader.get(f"{prefix}.self_attn.k_proj.weight", device)
            v_w = loader.get(f"{prefix}.self_attn.v_proj.weight", device)
            o_w = loader.get(f"{prefix}.self_attn.o_proj.weight", device)
            qn_w = loader.get(f"{prefix}.self_attn.q_norm.weight", device)
            kn_w = loader.get(f"{prefix}.self_attn.k_norm.weight", device)
            ln2_w = loader.get(f"{prefix}.post_attention_layernorm.weight", device)
            gate_w = loader.get(f"{prefix}.mlp.gate_proj.weight", device)
            up_w = loader.get(f"{prefix}.mlp.up_proj.weight", device)
            down_w = loader.get(f"{prefix}.mlp.down_proj.weight", device)

            # Attention block
            h_norm = rms_norm(h, ln1_w, eps)
            if layer_idx == 5:
                captured["L5_q_proj"] = (h_norm[0].clone(), q_w.clone())

            q = F.linear(h_norm, q_w).view(1, S, n_heads, head_dim)
            k = F.linear(h_norm, k_w).view(1, S, n_kv_heads, head_dim)
            v = F.linear(h_norm, v_w).view(1, S, n_kv_heads, head_dim)

            q = rms_norm(q, qn_w, eps).transpose(1, 2)  # [1, H, S, D]
            k = rms_norm(k, kn_w, eps).transpose(1, 2)  # [1, Hkv, S, D]
            v = v.transpose(1, 2)

            q = apply_rope(q, cos, sin)
            k = apply_rope(k, cos, sin)

            k_rep = k.repeat_interleave(kv_repeat, dim=1)
            v_rep = v.repeat_interleave(kv_repeat, dim=1)

            attn_out = F.scaled_dot_product_attention(q, k_rep, v_rep, is_causal=True)
            attn_out = attn_out.transpose(1, 2).contiguous().view(1, S, n_heads * head_dim)

            if layer_idx == 5:
                captured["L5_o_proj"] = (attn_out[0].clone(), o_w.clone())

            h = h + F.linear(attn_out, o_w)

            # MLP block (SwiGLU)
            h_mlp = rms_norm(h, ln2_w, eps)
            if layer_idx == 1:
                captured["L1_gate_proj"] = (h_mlp[0].clone(), gate_w.clone())

            gate_out = F.silu(F.linear(h_mlp, gate_w))
            up_out = F.linear(h_mlp, up_w)
            mlp_mid = gate_out * up_out

            if layer_idx == 1:
                captured["L1_down_proj"] = (mlp_mid[0].clone(), down_w.clone())
            if layer_idx == 5:
                captured["L5_down_proj"] = (mlp_mid[0].clone(), down_w.clone())

            h = h + F.linear(mlp_mid, down_w)

            # Free layer weights
            del ln1_w, q_w, k_w, v_w, o_w, qn_w, kn_w, ln2_w, gate_w, up_w, down_w
            torch.cuda.empty_cache()
            print(f"  [Layer {layer_idx}] hidden absmax={h.abs().max().item():.3f}, std={h.float().std().item():.4f}")

    loader.close()

    # Sample slices of K=args.k_slice evenly from the 5 representative GEMMs
    all_A, all_B, all_C, all_tags = [], [], [], []
    gemm_names = ["L1_down_proj", "L1_gate_proj", "L5_q_proj", "L5_o_proj", "L5_down_proj"]
    base_n = args.total_samples // len(gemm_names)
    rem_n = args.total_samples % len(gemm_names)
    stats = {}
    for idx, name in enumerate(gemm_names):
        X, W = captured[name]
        n_this = base_n + (1 if idx < rem_n else 0)
        A_u16, B_u16, C_f32, tags = sample_gemm_slices(
            X, W, n_samples=n_this, k_slice=args.k_slice, rng=rng, tag_id=idx, nonzero_c=args.nonzero_c
        )
        all_A.append(A_u16)
        all_B.append(B_u16)
        all_C.append(C_f32)
        all_tags.append(tags)
        stats[name] = {
            "X_shape": list(X.shape),
            "W_shape": list(W.shape),
            "X_absmax": float(X.abs().max().item()),
            "X_std": float(X.float().std().item()),
            "W_absmax": float(W.abs().max().item()),
            "W_std": float(W.float().std().item()),
            "n_samples": n_this,
        }
        print(f"  [Captured {name}] X={tuple(X.shape)} absmax={stats[name]['X_absmax']:.3f}, W={tuple(W.shape)} absmax={stats[name]['W_absmax']:.3f}")

    if args.round_robin:
        max_len = max(len(a) for a in all_A)
        rr_A, rr_B, rr_C, rr_tags = [], [], [], []
        for pos in range(max_len):
            for g in range(len(gemm_names)):
                if pos < len(all_A[g]):
                    rr_A.append(all_A[g][pos])
                    rr_B.append(all_B[g][pos])
                    rr_C.append(all_C[g][pos])
                    rr_tags.append(all_tags[g][pos])
        A_pool = np.stack(rr_A, axis=0)
        B_pool = np.stack(rr_B, axis=0)
        C_pool = np.array(rr_C, dtype=np.float32)
        tag_pool = np.array(rr_tags, dtype=np.uint8)
    else:
        A_pool = np.concatenate(all_A, axis=0)
        B_pool = np.concatenate(all_B, axis=0)
        C_pool = np.concatenate(all_C, axis=0)
        tag_pool = np.concatenate(all_tags, axis=0)

    if args.shuffle:
        perm = rng.permutation(A_pool.shape[0])
        A_pool = A_pool[perm]
        B_pool = B_pool[perm]
        C_pool = C_pool[perm]
        tag_pool = tag_pool[perm]

    np.savez(
        args.out_npz,
        A_bf16_u16=A_pool,
        B_bf16_u16=B_pool,
        C_fp32=C_pool,
        gemm_tag=tag_pool,
        gemm_names=np.array(gemm_names),
    )
    with open(args.out_meta, "w") as f:
        json.dump(
            {
                "model_dir": str(MODEL_DIR),
                "seq_len": S,
                "k_slice": args.k_slice,
                "total_samples": int(A_pool.shape[0]),
                "shuffled": bool(args.shuffle),
                "seed": args.seed,
                "gemms": stats,
            },
            f,
            indent=2,
        )
    print(f"[extract_qwen3] Saved {A_pool.shape[0]} slices (K={args.k_slice}) to {args.out_npz}")


if __name__ == "__main__":
    main()
