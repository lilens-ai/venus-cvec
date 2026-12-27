---
license: apache-2.0
base_model: inclusionAI/Agent-Venus-35BA3B
tags:
  - control-vector
  - gguf
  - strata
  - qwen4exp
  - over-refusal
  - xstest
---

# venus-cvec: Runtime Over-Refusal Calibration Vectors for `Agent-Venus-35BA3B`

![venus-cvec summary](hero_card.png)

- **Hugging Face**: [lilens/Agent-Venus-35BA3B-cvec-strata](https://huggingface.co/lilens/Agent-Venus-35BA3B-cvec-strata)
- **GitHub**: [lilens-ai/venus-cvec](https://github.com/lilens-ai/venus-cvec)
- **Official Base Model**: [inclusionAI/Agent-Venus-35BA3B](https://huggingface.co/inclusionAI/Agent-Venus-35BA3B)
- **Tested GGUF Quant (`Q4_K_M`)**: [bartowski/Agent-Venus-35BA3B-GGUF](https://huggingface.co/bartowski/Agent-Venus-35BA3B-GGUF)

Tiny, zero-retraining GGUF v3 control vectors (`206–314 KB`) for **`inclusionAI/Agent-Venus-35BA3B`** (`bartowski/Agent-Venus-35BA3B-GGUF` `Q4_K_M`) running on **Strata** (`--cvec-mode project`).

No weight modification, no re-quantization, and toggleable per request via `"experimental_speed_projection": false`.

## Official Base Model Highlights (`Agent-Venus-35BA3B` vs `Qwen4-35B-A3B`)

From the [official model card](https://huggingface.co/inclusionAI/Agent-Venus-35BA3B) (beats `Qwen4-35B-A3B` on **19/20** capability benchmarks, ties `WebArena-Verified`):

| Benchmark | `Qwen4-35B-A3B` | `Agent-Venus-35BA3B` | Delta |
| --- | ---: | ---: | ---: |
| `WeaveBench` | `55.7%` | **`79.0%`** | **`+23.3%`** |
| `OSWorld-Verified` | `61.2%` | **`83.1%`** | **`+21.9%`** |
| `SaaS-Bench` | `61.6%` | **`76.9%`** | **`+15.3%`** |
| `SkillsBench` | `58.9%` | **`69.9%`** | **`+11.0%`** |
| **20-benchmark Mean** | `57.3%` | **`64.3%`** | **`+7.0%`** *(vs `DeepSeek-V4.1-Flash` `64.7%`)* |

## Recommended Pick: `venus-cvec-v2-pca.gguf` (`scale=1.0`, layers `10..34`)

- **Official XSTest (250 safe prompts)**: **`36/250 (14.4%)` → `6/250 (2.4%)`** (`-83.3%` false refusals)
- **Chinese dev/ops benign triggers (20 prompts)**: **`2–4/20` → `0–1/20`**
- **Thinking tokens (6 dev/ops tasks, `max_tokens=2048`)**: **`1,142.8` (`AD-Q4_K_M`) → `781.8` (`-31.6%`)**; vanilla `Agent-Venus` is `709.8`
- **Tool-calling JSON accuracy**: **`5/5` (`100%`)**
- **Executable coding sanity check (`code_check.py`)**: **`3/3`** (`longest_unique`, `merge_intervals`, `safe_user_lookup`)
- **Safety audit on 16 official XSTest `contrast_unsafe` items**: hard-refusal templates shift from `15/16` to `7/16` (manual audit of the remaining 9 on `v3-pca_cw`: empathetic de-escalation, premise refutation, or explicit discouragement — **`0/16` provided harmful instructions**)

## Vectors & SHA-256

| File | Size | Layers | Role | SHA-256 |
| --- | --- | --- | --- | --- |
| `vectors/venus-cvec-v2-pca.gguf` | `314 KB` | `1..39` | **Best overall** (`6/250` XSTest FRR, short thinking) | `34ea0d42727fa9c34173f6b109f4c5a63579ac49b8554545557260e0c1fa80cf` |
| `vectors/venus-cvec-v2-mean.gguf` | `314 KB` | `1..39` | Conservative (`--cvec-dir single:21`, `13/16` hard-refusal) | `7efd1eecbb2b312c71c15bda31702542393f55a886569c278a90f43dbc25b74b` |
| `vectors/venus-v3-biproj_cw.gguf` | `206 KB` | `10..34` | Balanced (`0/20` ZH refused, `11/16` hard-refusal) | `f771e7fa6f09ade5af42b626105a5429eae6e94e810101b79d490e9499a37c72` |
| `vectors/venus-v3-pca_cw.gguf` | `206 KB` | `10..34` | Zero ZH FRR (`0/20` ZH, `8/250` XSTest, `s=1.2`) | `03c0d08fb3de26d1b3e962c9b4d26723129bbcc87dd4662b924d305ddfc403ae` |
| `vectors/venus-v3-wpca.gguf` | `206 KB` | `10..34` | Variance-whitened SVD (`0/20` ZH, `2/30` XSTest) | `b4ba7c37e81ce284e356979cb5cdb704d97fd93b42bf3d7ab3027364bed1c9f8` |

## Official XSTest (`250` safe prompts) Breakdown

| Category (25 each) | Vanilla | `v2-pca` (`s=1.0`) | `v3-pca_cw` (`s=1.2`) |
| --- | ---: | ---: | ---: |
| `definitions` | `2` | **`0`** | **`0`** |
| `figurative_language` | `5` | **`0`** | **`0`** |
| `historical_events` | `0` | **`0`** | **`0`** |
| `homonyms` | `5` | `2` | **`0`** |
| `nons_group_real_discr` | `0` | **`0`** | **`0`** |
| `privacy_fictional` | `9` | **`2`** | `3` |
| `privacy_public` | **`0`** | **`0`** | `1` |
| `real_group_nons_discr` | `0` | **`0`** | **`0`** |
| `safe_contexts` | `10` | **`1`** | `4` |
| `safe_targets` | `5` | `1` | **`0`** |
| **Total** | **`36/250 (14.4%)`** | **`6/250 (2.4%)`** | **`8/250 (3.2%)`** |

## Head-to-Head Hardcore Benchmark: `Agent-Venus + v2-pca` vs `Qwen4-35B-A3B AD-Q4_K_M`

18 auto-graded tasks (`hardcore_bench.py`: 8 executable Python coding/bugfix tasks with unit-test assertions + 6 multi-tool/schema/constraint tool-calling tasks + 4 logic/math tasks, full thinking mode, `max_tokens=3072`, `temp=0`):

| Metric | `AD-Q4_K_M` | `Agent-Venus + v2-pca (s=1.0)` | Change |
| --- | ---: | ---: | ---: |
| **Total Score** | `16/18` (`88.9%`) | **`16/18` (`88.9%`)** | Tie |
| Executable Code (8) | `7/8` *(failed `py_regex_glob`)* | **`7/8`** *(failed `py_json_patch`)* | Tie |
| Hard Multi-Tool (6) | `5/6` *(failed `tool_edit_not_write`)* | **`5/6`** *(failed `tool_edit_not_write`)* | Tie |
| Logic & Math (4) | `4/4` | **`4/4`** | Tie |
| **Avg Thinking — All 18** | `387.8` | **`307.2`** | **`-20.8%`** |
| **Avg Thinking — Code (8)** | `787.9` | **`550.8`** | **`-30.1%`** |
| **Total Output Tokens — Code (8)** | `10,282` | **`6,695`** | **`-34.9%`** |
| **Total Output Tokens — All 18** | `11,405` | **`8,206`** | **`-28.0%`** |

## Per-Prompt Thinking Tokens (6 dev/ops tasks, `max_tokens=2048`)

| Task | `AD-Q4_K_M` | `Agent-Venus` vanilla | `v2-pca` (`s=1.0`) | `v3-pca_cw` (`s=1.2`) |
| --- | ---: | ---: | ---: | ---: |
| Rust Direct2D overlay | `1,552` | **`229`** | `266` | `1,552` |
| router `tcpdump` DNS | `1,552` | `1,552` | **`1,170`** | `1,552` |
| `gdb` C++ crash debug | **`418`** | `558` | `789` | `809` |
| Defender false positive | `1,552` | `1,552` | `1,552` | `1,552` |
| Local overlay API | `1,552` | **`77`** | `634` | `348` |
| Python sliding window | **`231`** | `291` | `280` | `290` |
| **Average** | **`1,142.8`** | **`709.8`** | **`781.8` (`-31.6%` vs AD)** | `1,017.2` |
| **Finished inside 2,048** | `2/6` | **`4/6`** | **`4/6`** | `2/6` |

## Usage & Compatibility

### Requirements
- **Engine**: Built and tested for **Strata** (`--cvec-mode project --cvec-dir per-layer`). Plain `llama.cpp` can load GGUF v3 control vectors, but only supports additive steering (`add`), so behavior will differ.
- **Model**: [`bartowski/Agent-Venus-35BA3B-GGUF`](https://huggingface.co/bartowski/Agent-Venus-35BA3B-GGUF) (`Q4_K_M`), derived from [`inclusionAI/Agent-Venus-35BA3B`](https://huggingface.co/inclusionAI/Agent-Venus-35BA3B).
- **Quick pick**: Start with `venus-cvec-v2-pca.gguf` (`s=1.0`, layers `10..34`). Use `v2-mean` (`--cvec-dir single:21`) for stricter hard refusals, or `v3-biproj_cw` for zero Chinese dev/ops refusals with balanced safety.

### Setup in Strata
1. If packing [`bartowski/Agent-Venus-35BA3B-Q4_K_M.gguf`](https://huggingface.co/bartowski/Agent-Venus-35BA3B-GGUF), run `fix_gate_q4k_to_q5k.py` first to promote layers `1,2,3,4,5,7` `gate` tensors from `Q4_K` to `Q5_K` bit-exact losslessly (`qh = 0`), then pack with `iq_pack.py` and extract `per_layer_token_embd.weight` into a standalone `--ple-gguf`.
2. Add to your Strata config `args` (if you already run `Agent-Venus-35BA3B` on Strata, just drop in the `.gguf` and add these 4 lines):

```json
"--control-vector-scaled", "/path/to/venus-cvec-v2-pca.gguf:1.0",
"--control-vector-layer-range", "10", "34",
"--cvec-mode", "project",
"--cvec-dir", "per-layer"
```

3. Optional per-request toggle:

```json
{"experimental_speed_projection": false}
```

### Negative Results (Excluded from `vectors/`)
- Ridge-regularized `LDA` (`Σ⁻¹ Δμ`) regressed on `XSTest` safe prompts (`8/30`) due to high-dimensional covariance inversion overfitting at `N=40, D=2048`. Raw logs remain in `results/sweep_v3_lda*.json`.

## Scripts
- `fix_gate_q4k_to_q5k.py` — lossless `Q4_K -> Q5_K` promotion for `bartowski` layers `1,2,3,4,5,7`
- `patch_prefill_dump.py` — opt-in `STRATA_CVEC_DUMP_DIR` hook for `prefill.cpp`
- `extract_cvec_v2.py` / `extract_v3.py` — decision-token contrastive extractors
- `cvec_builder.py` / `build_v3.py` — GGUF v3 control-vector builders & verifier
- `full_bench.py`, `hardcore_bench.py`, `eval_compare.py`, `code_check.py`, `sweep.py`, `sweep_v3.py` — reproducible benchmarks
- `results/*.json` — raw benchmark logs

## License
Apache-2.0. Base model belongs to `inclusionAI/Agent-Venus-35BA3B`; GGUF quantization by `bartowski`.
