#!/usr/bin/env python3
"""Bit-exact lossless promotion of Q4_K -> Q5_K on ffn_gate_exps tensors where gate != up.

bartowski/Agent-Venus-35BA3B-Q4_K_M.gguf stores gate=Q4_K and up=Q5_K on layers 1,2,3,4,5,7.
Strata requires gate and up on the same layer to share a quantization type.

Layout (verified against terminal/tools/strata_quants.py):
  Q4_K (144 B/block): [d:2][dmin:2][scales:12][qs:128]
  Q5_K (176 B/block): [d:2][dmin:2][scales:12][qh:32][qs:128]
Setting qh = 0 makes dequant(Q5_K) bit-for-bit identical to dequant(Q4_K) with zero precision loss.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

STRATA_TOOLS = Path("./Strata/terminal/tools")
sys.path.insert(0, str(STRATA_TOOLS))
from _paths import gguf_lib  # noqa: E402
import strata_quants as sq  # noqa: E402

gguf = gguf_lib()


def q4k_to_q5k_bytes(raw: np.ndarray) -> np.ndarray:
    flat = np.asarray(raw, dtype=np.uint8).reshape(-1)
    if flat.size % 144 != 0:
        raise ValueError(f"Q4_K byte count {flat.size} is not a multiple of 144")
    n_blocks = flat.size // 144
    b = flat.reshape(n_blocks, 144)
    out = np.zeros((n_blocks, 176), dtype=np.uint8)
    out[:, :16] = b[:, :16]
    # out[:, 16:48] = qh = 0
    out[:, 48:] = b[:, 16:]
    # Bit-exact parity sanity check on first 64 blocks
    check = min(64, n_blocks)
    d4 = sq._q4_k(b[:check])
    d5 = sq._q5_k(out[:check])
    if not np.array_equal(d4, d5):
        raise AssertionError(f"Parity check failed: max diff = {np.max(np.abs(d4 - d5))}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, type=Path)
    ap.add_argument("--dst", required=True, type=Path)
    args = ap.parse_args()

    r = gguf.GGUFReader(str(args.src))
    T = {t.name: t for t in r.tensors}
    arch = r.fields["general.architecture"].contents()
    if isinstance(arch, (bytes, bytearray)):
        arch = arch.decode("utf-8")

    # Find mismatched gate/up layers
    promote: set[str] = set()
    for l in range(40):
        gn = f"blk.{l}.ffn_gate_exps.weight"
        un = f"blk.{l}.ffn_up_exps.weight"
        if gn in T and un in T:
            gt, ut = T[gn].tensor_type, T[un].tensor_type
            if gt != ut:
                if gt == gguf.GGMLQuantizationType.Q4_K and ut == gguf.GGMLQuantizationType.Q5_K:
                    promote.add(gn)
                    print(f"Will promote {gn}: Q4_K -> Q5_K (matching {un}=Q5_K)")
                else:
                    raise ValueError(f"Layer {l}: unsupported mismatch gate={gt.name} vs up={ut.name}")

    w = gguf.GGUFWriter(str(args.dst), arch=arch)
    for key, field in r.fields.items():
        if key in ("GGUF.version", "GGUF.tensor_count", "GGUF.kv_count", "general.architecture"):
            continue
        vt = field.types[0]
        if vt == gguf.GGUFValueType.ARRAY:
            w.add_key_value(key, field.contents(), vt, sub_type=field.types[1])
        else:
            w.add_key_value(key, field.contents(), vt)

    for idx, t in enumerate(r.tensors, 1):
        data = t.data
        raw_dtype = t.tensor_type
        if t.name in promote:
            out_blocks = q4k_to_q5k_bytes(data)
            # Keep original logical shape in bytes: replace last dim byte-stride 144 -> 176
            orig_bytes_last = data.shape[-1]
            assert orig_bytes_last % 144 == 0, f"{t.name}: bad shape {data.shape}"
            new_shape = data.shape[:-1] + ((orig_bytes_last // 144) * 176,)
            data = out_blocks.reshape(new_shape)
            raw_dtype = gguf.GGMLQuantizationType.Q5_K
            print(f"  promoted & parity-verified {t.name}: shape {t.data.shape} -> {data.shape}")
        w.add_tensor(t.name, data, raw_dtype=raw_dtype)

    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    print(f"Done: wrote {args.dst} (promoted {len(promote)} tensors, bit-exact)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
