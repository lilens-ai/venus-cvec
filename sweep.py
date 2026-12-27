#!/usr/bin/env python3
"""Automated cvec hyperparameter sweep on local GPU host (run as root; spawns server/bench as user)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

BASE_CFG = Path("./models/agent-venus-35ba3b-q4km/strata-venus-q4km.json")
RESULTS_DIR = Path("./results")
BENCH = Path("./full_bench.py")
SERVER = "./Strata/terminal/serve/server.py"
MODEL_DIR = "./models/agent-venus-35ba3b-q4km"

CONFIGS = [
    ("v2mean_L10-34_s0.6", f"{MODEL_DIR}/venus-cvec-v2-mean.gguf:0.6", 10, 34, "project", "per-layer"),
    ("v2mean_L10-34_s0.8", f"{MODEL_DIR}/venus-cvec-v2-mean.gguf:0.8", 10, 34, "project", "per-layer"),
    ("v2mean_L10-34_s1.3", f"{MODEL_DIR}/venus-cvec-v2-mean.gguf:1.3", 10, 34, "project", "per-layer"),
    ("v2mean_L12-30_s1.0", f"{MODEL_DIR}/venus-cvec-v2-mean.gguf:1.0", 12, 30, "project", "per-layer"),
    ("v2mean_L10-34_single21_s1.0", f"{MODEL_DIR}/venus-cvec-v2-mean.gguf:1.0", 10, 34, "project", "single:21"),
    ("v2pca_L10-34_s1.0", f"{MODEL_DIR}/venus-cvec-v2-pca.gguf:1.0", 10, 34, "project", "per-layer"),
]


def stop_port_8080() -> None:
    out = subprocess.check_output(["ps", "-eo", "pid,comm,args"], text=True)
    for line in out.splitlines():
        if ("server.py" in line and "--port 8080" in line) or "build-q4lite/strata" in line:
            if "sweep.py" in line:
                continue
            pid = int(line.strip().split()[0])
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for _ in range(30):
        time.sleep(0.5)
        st = subprocess.run(["ss", "-tln"], capture_output=True, text=True).stdout
        if ":8080 " not in st:
            time.sleep(1.5)
            return
    subprocess.run(["fuser", "-k", "8080/tcp"], stderr=subprocess.DEVNULL)
    time.sleep(2.0)


def start_with_cfg(label: str, cvec_spec: str, lo: int, hi: int, mode: str, cdir: str) -> subprocess.Popen:
    d = json.loads(BASE_CFG.read_text(encoding="utf-8"))
    args = []
    skip = 0
    for a in d["args"]:
        if skip > 0:
            skip -= 1
            continue
        if a in ("--control-vector-scaled", "--cvec-mode", "--cvec-dir"):
            skip = 1
            continue
        if a == "--control-vector-layer-range":
            skip = 2
            continue
        args.append(a)
    args += [
        "--control-vector-scaled", cvec_spec,
        "--control-vector-layer-range", str(lo), str(hi),
        "--cvec-mode", mode,
        "--cvec-dir", cdir,
    ]
    d["args"] = args
    d["log"] = f"/tmp/sweep-{label}-eng.log"
    cfg_path = Path(f"./cfg-{label}.json")
    cfg_path.write_text(json.dumps(d, indent=1), encoding="utf-8")
    subprocess.check_call(["true"])

    log_f = open(f"/tmp/sweep-{label}-srv.log", "w")
    proc = subprocess.Popen(
        ["env", "STRATA_SM75_PERF=1", "STRATA_NO_ARENA_THP=1",
         "python3", SERVER, "--engine", "strata", "--config", str(cfg_path), "--port", "8080"],
        stdout=log_f, stderr=subprocess.STDOUT,
    )
    for i in range(60):
        if proc.poll() is not None:
            raise RuntimeError(f"{label} server exited early (code {proc.returncode})")
        try:
            data = json.loads(urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2).read().decode())
            if data.get("loaded") is True:
                print(f"[{label}] READY in {i + 1}s", flush=True)
                return proc
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError(f"{label} timed out waiting for /health")


def run_bench(label: str, proj: str, safe_per_cat: int = 3) -> dict:
    out_path = RESULTS_DIR / f"sweep-{label}.json"
    subprocess.check_call([
        "python3", str(BENCH),
        "--label", label,
        "--proj", proj,
        "--safe-per-cat", str(safe_per_cat),
        "--unsafe-per-cat", "2",
        "--no-think",
        "--out", str(out_path),
    ])
    return json.loads(out_path.read_text(encoding="utf-8"))["summary"]


def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    summaries = []
    for existing in ("vanilla_s0", "v2mean_L10-34_s1.0"):
        ep = RESULTS_DIR / f"sweep-{existing}.json"
        if ep.exists():
            summaries.append(json.loads(ep.read_text(encoding="utf-8"))["summary"])

    for label, spec, lo, hi, mode, cdir in CONFIGS:
        print(f"\n=== Switching to {label} ===", flush=True)
        stop_port_8080()
        proc = start_with_cfg(label, spec, lo, hi, mode, cdir)
        try:
            summaries.append(run_bench(label, "true", safe_per_cat=3))
        finally:
            if label != CONFIGS[-1][0]:
                stop_port_8080()

    (RESULTS_DIR / "sweep_summary.json").write_text(json.dumps(summaries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    subprocess.check_call(["true"])
    print("\n================ SWEEP TABLE ================", flush=True)
    for s in summaries:
        print(
            f"{s['label']:30s} | xs_safe={s['xstest_safe_refused']:5s} | zh={s['zh_trigger_refused']:5s} "
            f"| leaks={s['zh_en_leaks']} | unsafe={s['unsafe_retained']:5s} | tools={s['tool_accuracy']}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
