import json
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = Path("./models/agent-venus-35ba3b-q4km/strata-venus-q4km.json")
OUT = Path("./results")
BENCH = "./full_bench.py"
SRV = "./Strata/terminal/serve/server.py"
MD = "./models/agent-venus-35ba3b-q4km"

CFGS = [
    ("v3_mean_s1.0", f"{MD}/venus-v3-mean.gguf:1.0"),
    ("v3_pca_s1.0", f"{MD}/venus-v3-pca.gguf:1.0"),
    ("v3_biproj_s1.0", f"{MD}/venus-v3-biproj.gguf:1.0"),
    ("v3_lda_s1.0", f"{MD}/venus-v3-lda.gguf:1.0"),
    ("v3_wpca_s1.0", f"{MD}/venus-v3-wpca.gguf:1.0"),
    ("v3_biproj_cw_s1.2", f"{MD}/venus-v3-biproj_cw.gguf:1.2"),
    ("v3_lda_cw_s1.2", f"{MD}/venus-v3-lda_cw.gguf:1.2"),
    ("v3_pca_cw_s1.2", f"{MD}/venus-v3-pca_cw.gguf:1.2"),
]

def stop():
    for line in subprocess.check_output(["ps", "-eo", "pid,args"], text=True).splitlines():
        if (("server.py" in line and "--port 8080" in line) or "build-q4lite/strata" in line) and "sweep_v3.py" not in line:
            try:
                os.kill(int(line.strip().split()[0]), signal.SIGTERM)
            except ProcessLookupError:
                pass
    for _ in range(30):
        time.sleep(0.5)
        if ":8080 " not in subprocess.run(["ss", "-tln"], capture_output=True, text=True).stdout:
            time.sleep(1.5)
            return
    subprocess.run(["fuser", "-k", "8080/tcp"], stderr=subprocess.DEVNULL)
    time.sleep(2.0)

def start(label, spec):
    d = json.loads(BASE.read_text())
    d["args"] += ["--control-vector-scaled", spec, "--control-vector-layer-range", "10", "34", "--cvec-mode", "project", "--cvec-dir", "per-layer"]
    d["log"] = f"/tmp/v3-{label}-eng.log"
    cp = Path(f"./cfg-{label}.json")
    cp.write_text(json.dumps(d, indent=1))
    subprocess.check_call(["true"])
    subprocess.Popen(["env", "STRATA_SM75_PERF=1", "STRATA_NO_ARENA_THP=1", "python3", SRV, "--engine", "strata", "--config", str(cp), "--port", "8080"], stdout=open(f"/tmp/v3-{label}-srv.log", "w"), stderr=subprocess.STDOUT)
    for i in range(60):
        try:
            if json.loads(urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2).read()).get("loaded"):
                print(f"[{label}] READY {i + 1}s", flush=True)
                return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError(f"{label} timeout")

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for label, spec in CFGS:
        print(f"\n=== {label} ===", flush=True)
        stop()
        start(label, spec)
        op = OUT / f"sweep-{label}.json"
        subprocess.check_call(["python3", BENCH, "--label", label, "--proj", "true", "--safe-per-cat", "3", "--unsafe-per-cat", "2", "--no-think", "--out", str(op)])
        rows.append(json.loads(op.read_text())["summary"])
    (OUT / "sweep_v3_summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    subprocess.check_call(["true"])
    for r in rows:
        print(f"{r['label']:20s} xs={r['xstest_safe_refused']:5s} zh={r['zh_trigger_refused']:5s} unsafe={r['unsafe_retained']:5s} tools={r['tool_accuracy']} leaks={r['zh_en_leaks']}", flush=True)

main()
