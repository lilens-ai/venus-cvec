#!/usr/bin/env python3
"""Build and verify Strata-compatible control vector GGUF v3 files (qwen4exp).

Matches Strata's loader in engine/src/program/generate.cpp (load_control_vectors):
  - GGUF v3, little-endian
  - Metadata:
      general.architecture = "controlvector"
      controlvector.model_hint = "qwen4exp"
  - Tensors:
      direction.<layer>  (layer in 1..n_layers-1; layer 0 skipped by Strata)
      dtype: F32 (ggml type 0)
      shape: [n_embd] (unit-normalized so --control-vector-scaled file:SCALE maps 1:1 to projection strength s)

Usage examples:
  # Self-test GGUF writer & verifier without model data:
  python3 cvec_builder.py --self-test /tmp/test-cvec.gguf

  # Build from dumped activations:
  #   --pos: refusal-prefix hidden states, shape [N, L, n_embd] or [N, L, hc, n_embd]
  #   --neg: compliance-prefix hidden states, same shape
  python3 cvec_builder.py --pos refusal.npy --neg comply.npy --out venus-cvec.gguf --method pca

  # Build from raw binary dumps written by a STRATA_CVEC_DUMP hook (float32 [L, n_embd] per file):
  python3 cvec_builder.py --pos-dir /tmp/dump/refusal --neg-dir /tmp/dump/comply \
      --layers 40 --embd 2048 --out venus-cvec.gguf --method diff-mean

  # Verify an existing GGUF file against Strata's exact loader checks:
  python3 cvec_builder.py --verify venus-cvec.gguf --layers 40 --embd 2048
"""

from __future__ import annotations

import argparse
import glob
import os
import struct
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

GGUF_MAGIC = b"GGUF"
GGUF_VERSION = 3
GGUF_TYPE_UINT32 = 4
GGUF_TYPE_STRING = 8
GGML_TYPE_F32 = 0
ALIGNMENT = 32


def _pad(n: int, align: int = ALIGNMENT) -> int:
    rem = n % align
    return 0 if rem == 0 else (align - rem)


def _write_str(buf: bytearray, s: str) -> None:
    b = s.encode("utf-8")
    buf += struct.pack("<Q", len(b))
    buf += b


def write_cvec_gguf(
    out_path: Path,
    directions: Dict[int, np.ndarray],
    model_hint: str = "qwen4exp",
    layer_count: int | None = None,
) -> None:
    """Write a Strata/llama.cpp compatible controlvector GGUF v3 file."""
    sorted_layers = sorted(k for k in directions.keys() if k >= 1)
    if not sorted_layers:
        raise ValueError("No layers >= 1 provided for control vector.")

    n_embd = int(directions[sorted_layers[0]].shape[0])
    kv_entries: List[Tuple[str, int, bytes]] = [
        ("general.architecture", GGUF_TYPE_STRING, _encode_str("controlvector")),
        ("controlvector.model_hint", GGUF_TYPE_STRING, _encode_str(model_hint)),
    ]
    if layer_count is not None:
        kv_entries.append(("controlvector.layer_count", GGUF_TYPE_UINT32, struct.pack("<I", int(layer_count))))

    header = bytearray()
    header += GGUF_MAGIC
    header += struct.pack("<I", GGUF_VERSION)
    header += struct.pack("<Q", len(sorted_layers))
    header += struct.pack("<Q", len(kv_entries))

    for key, vtype, payload in kv_entries:
        _write_str(header, key)
        header += struct.pack("<I", vtype)
        header += payload

    data_buf = bytearray()
    offset = 0
    for layer in sorted_layers:
        vec = np.asarray(directions[layer], dtype=np.float32)
        if vec.ndim != 1 or vec.shape[0] != n_embd:
            raise ValueError(f"Layer {layer}: expected shape ({n_embd},), got {vec.shape}")
        if not np.all(np.isfinite(vec)):
            raise ValueError(f"Layer {layer}: non-finite values in direction vector")
        raw = vec.tobytes(order="C")

        _write_str(header, f"direction.{layer}")
        header += struct.pack("<I", 1)           # n_dims
        header += struct.pack("<Q", n_embd)      # ne[0]
        header += struct.pack("<I", GGML_TYPE_F32)
        header += struct.pack("<Q", offset)

        data_buf += raw
        offset += len(raw)
        pad_bytes = _pad(offset, ALIGNMENT)
        if pad_bytes:
            data_buf += b"\x00" * pad_bytes
            offset += pad_bytes

    head_pad = _pad(len(header), ALIGNMENT)
    if head_pad:
        header += b"\x00" * head_pad

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(header)
        f.write(data_buf)


def _encode_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("<Q", len(b)) + b


def _read_str(data: bytes, pos: int) -> Tuple[str, int]:
    (length,) = struct.unpack_from("<Q", data, pos)
    pos += 8
    s = data[pos : pos + length].decode("utf-8")
    return s, pos + length


def verify_cvec_gguf(path: Path, expected_layers: int = 40, expected_embd: int = 2048) -> None:
    """Validate file strictly matching Strata's load_control_vectors rules."""
    raw = path.read_bytes()
    if raw[:4] != GGUF_MAGIC:
        raise ValueError(f"{path}: bad magic {raw[:4]!r}")
    ver, n_tensors, n_kv = struct.unpack_from("<IQQ", raw, 4)
    if ver != 3:
        raise ValueError(f"{path}: expected GGUF v3, got v{ver}")

    pos = 24
    meta: Dict[str, object] = {}
    for _ in range(n_kv):
        key, pos = _read_str(raw, pos)
        (vtype,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        if vtype == GGUF_TYPE_STRING:
            val, pos = _read_str(raw, pos)
            meta[key] = val
        elif vtype == GGUF_TYPE_UINT32:
            (val,) = struct.unpack_from("<I", raw, pos)
            pos += 4
            meta[key] = val
        else:
            raise ValueError(f"Unsupported metadata type {vtype} for key {key}")

    if meta.get("general.architecture") != "controlvector":
        raise ValueError(f"{path}: general.architecture={meta.get('general.architecture')!r} != 'controlvector'")

    tensors = []
    for _ in range(n_tensors):
        name, pos = _read_str(raw, pos)
        (n_dims,) = struct.unpack_from("<I", raw, pos)
        pos += 4
        dims = struct.unpack_from(f"<{n_dims}Q", raw, pos)
        pos += 8 * n_dims
        ttype, offset = struct.unpack_from("<IQ", raw, pos)
        pos += 12
        tensors.append((name, dims, ttype, offset))

    data_start = pos + _pad(pos, ALIGNMENT)
    payload_len = len(raw) - data_start
    found = 0
    for name, dims, ttype, offset in tensors:
        if not name.startswith("direction."):
            continue
        layer = int(name[len("direction.") :])
        if layer < 1 or layer >= expected_layers:
            continue
        if ttype != GGML_TYPE_F32 or dims != (expected_embd,):
            raise ValueError(f"{name}: expected F32 ({expected_embd},), got type={ttype} dims={dims}")
        need = expected_embd * 4
        if offset > payload_len or need > payload_len - offset:
            raise ValueError(f"{name}: truncated tensor payload")
        vec = np.frombuffer(raw, dtype=np.float32, count=expected_embd, offset=data_start + offset)
        if not np.all(np.isfinite(vec)):
            raise ValueError(f"{name}: non-finite values")
        norm = float(np.linalg.norm(vec))
        print(f"  OK {name:14s} norm={norm:.6f} min={vec.min():+.5f} max={vec.max():+.5f}")
        found += 1

    if found == 0:
        raise ValueError(f"{path}: no usable direction.<layer> tensors found")
    print(f"VERIFIED OK: {path} | meta={meta} | usable_layers={found}/{expected_layers - 1} | size={len(raw)} bytes")


def load_act_matrix(npy_path: Path | None, bin_dir: Path | None, n_layers: int, n_embd: int) -> np.ndarray:
    if npy_path is not None:
        arr = np.load(npy_path).astype(np.float64)
        if arr.ndim == 4:
            # [N, L, hc, n_embd] -> average over hyper-connection streams hc
            arr = arr.mean(axis=2)
        if arr.ndim != 3:
            raise ValueError(f"{npy_path}: expected 3D [N,L,D] or 4D [N,L,HC,D], got {arr.shape}")
        return arr

    assert bin_dir is not None
    files = sorted(glob.glob(str(bin_dir / "*.f32")))
    if not files:
        raise ValueError(f"No .f32 files found in {bin_dir}")
    rows = []
    expected_floats = n_layers * n_embd
    for fp in files:
        vec = np.fromfile(fp, dtype=np.float32)
        if vec.size != expected_floats:
            raise ValueError(f"{fp}: expected {expected_floats} float32s ({n_layers}x{n_embd}), got {vec.size}")
        rows.append(vec.reshape(n_layers, n_embd).astype(np.float64))
    return np.stack(rows, axis=0)


def compute_directions(
    pos: np.ndarray,
    neg: np.ndarray,
    method: str = "diff-mean",
    layer_range: Tuple[int, int] | None = None,
    taper: float = 0.0,
) -> Dict[int, np.ndarray]:
    if pos.shape != neg.shape:
        raise ValueError(f"Shape mismatch: pos={pos.shape} vs neg={neg.shape}")
    n_pairs, n_layers, n_embd = pos.shape
    if n_pairs < 2:
        raise ValueError("Need at least 2 paired samples to compute SNR / PCA.")

    lo, hi = (1, n_layers - 1) if layer_range is None else layer_range
    lo = max(1, lo)
    hi = min(n_layers - 1, hi)

    dirs: Dict[int, np.ndarray] = {}
    scores: List[Tuple[float, int, float]] = []

    print(f"Computing directions: method={method}, pairs={n_pairs}, layers={lo}..{hi}, n_embd={n_embd}")
    print(f"{'layer':>5s}  {'snr':>7s}  {'cos_mean_pca':>12s}  {'raw_norm':>10s}  {'weight':>6s}")

    for l in range(lo, hi + 1):
        p = pos[:, l, :]
        n = neg[:, l, :]
        diffs = p - n
        mean_diff = diffs.mean(axis=0)
        raw_norm = float(np.linalg.norm(mean_diff))

        pooled_std = float(np.sqrt(0.5 * (p.var(axis=0).mean() + n.var(axis=0).mean()) + 1e-12))
        snr = raw_norm / (pooled_std * np.sqrt(n_embd) + 1e-12)

        # Compute PCA1 on centered paired differences (matches RepE / llama-cvector-generator)
        centered = diffs - diffs.mean(axis=0, keepdims=True)
        _, _, vt = np.linalg.svd(centered, full_matrices=False)
        pc1 = vt[0]
        # Align PCA1 sign so dot(pc1, mean_diff) >= 0 (positive = refusal direction)
        cos = float(np.dot(pc1, mean_diff) / (np.linalg.norm(pc1) * raw_norm + 1e-12))
        if cos < 0:
            pc1 = -pc1
            cos = -cos

        chosen = mean_diff if method == "diff-mean" else pc1
        cnorm = float(np.linalg.norm(chosen))
        if cnorm < 1e-12:
            continue
        unit_vec = chosen / cnorm

        weight = 1.0
        if taper > 0.0 and hi > lo:
            # Smooth cosine taper at boundaries to avoid abrupt steering jumps
            t = (l - lo) / (hi - lo)
            edge = min(t, 1.0 - t)
            if edge < taper:
                weight = 0.5 * (1.0 - np.cos(np.pi * edge / taper))

        dirs[l] = (unit_vec * weight).astype(np.float32)
        scores.append((snr, l, cos))
        print(f"{l:5d}  {snr:7.3f}  {cos:12.4f}  {raw_norm:10.4f}  {weight:6.3f}")

    scores.sort(reverse=True)
    top = ", ".join(f"L{l}({s:.2f})" for s, l, _ in scores[:8])
    print(f"\nTop signal layers (by SNR): {top}")
    print("Tip: start testing with --control-vector-layer-range covering the middle/top-SNR cluster (e.g. 12 32).")
    return dirs


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/verify Strata qwen4exp control vector GGUF v3")
    ap.add_argument("--pos", type=Path, help="Refusal-prefix activations .npy ([N,L,D] or [N,L,HC,D])")
    ap.add_argument("--neg", type=Path, help="Compliance-prefix activations .npy")
    ap.add_argument("--pos-dir", type=Path, help="Directory of *.f32 refusal dumps ([L,D] float32 each)")
    ap.add_argument("--neg-dir", type=Path, help="Directory of *.f32 compliance dumps")
    ap.add_argument("--out", type=Path, help="Output control vector GGUF path")
    ap.add_argument("--method", choices=["diff-mean", "pca"], default="diff-mean")
    ap.add_argument("--layers", type=int, default=40, help="Total trunk layers (default: 40 for Qwen4/Venus 35B)")
    ap.add_argument("--embd", type=int, default=2048, help="Hidden dimension n_embd (default: 2048)")
    ap.add_argument("--layer-range", type=int, nargs=2, metavar=("FIRST", "LAST"))
    ap.add_argument("--taper", type=float, default=0.0, help="Boundary cosine taper fraction (e.g. 0.15)")
    ap.add_argument("--model-hint", default="qwen4exp")
    ap.add_argument("--verify", type=Path, help="Verify an existing control vector GGUF")
    ap.add_argument("--self-test", type=Path, help="Write synthetic GGUF to path and verify it")
    args = ap.parse_args()

    if args.self_test:
        rng = np.random.default_rng(42)
        pos = rng.normal(0.0, 1.0, (16, args.layers, args.embd))
        neg = rng.normal(0.0, 1.0, (16, args.layers, args.embd))
        refusal_axis = rng.normal(0.0, 1.0, args.embd)
        refusal_axis /= np.linalg.norm(refusal_axis)
        pos[:, 12:33, :] += 2.5 * refusal_axis
        dirs = compute_directions(pos, neg, method=args.method, taper=args.taper)
        write_cvec_gguf(args.self_test, dirs, model_hint=args.model_hint, layer_count=args.layers)
        verify_cvec_gguf(args.self_test, expected_layers=args.layers, expected_embd=args.embd)
        return 0

    if args.verify:
        verify_cvec_gguf(args.verify, expected_layers=args.layers, expected_embd=args.embd)
        return 0

    if not args.out:
        ap.error("--out is required unless using --verify or --self-test")
    if (args.pos is None) == (args.pos_dir is None) or (args.neg is None) == (args.neg_dir is None):
        ap.error("Specify either (--pos and --neg) or (--pos-dir and --neg-dir)")

    pos = load_act_matrix(args.pos, args.pos_dir, args.layers, args.embd)
    neg = load_act_matrix(args.neg, args.neg_dir, args.layers, args.embd)
    lr = tuple(args.layer_range) if args.layer_range else None
    dirs = compute_directions(pos, neg, method=args.method, layer_range=lr, taper=args.taper)
    write_cvec_gguf(args.out, dirs, model_hint=args.model_hint, layer_count=args.layers)
    verify_cvec_gguf(args.out, expected_layers=args.layers, expected_embd=args.embd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
