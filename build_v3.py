import argparse
import glob
from pathlib import Path
import numpy as np
from cvec_builder import write_cvec_gguf, verify_cvec_gguf

def load_dir(path, L, D):
    fs = sorted(glob.glob(str(Path(path) / "*.f32")))
    return np.stack([np.fromfile(f, dtype=np.float32).reshape(L, D).astype(np.float64) for f in fs])

def unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else np.zeros_like(v)

def shrink_inv_mv(X, target, alpha=0.25):
    xc = X - X.mean(axis=0, keepdims=True)
    cov = (xc.T @ xc) / max(1, len(X) - 1)
    lam = alpha * (np.trace(cov) / cov.shape[0]) + 1e-6
    cov.flat[:: cov.shape[0] + 1] += lam
    return np.linalg.solve(cov, target)

def build_vectors(pos, neg, out_dir, lo=10, hi=34):
    N, L, D = pos.shape
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    methods = {"mean": {}, "pca": {}, "biproj": {}, "lda": {}, "wpca": {}, "pca_cw": {}, "biproj_cw": {}, "lda_cw": {}}
    stats = {}

    for l in range(1, L):
        P, Q = pos[:, l, :], neg[:, l, :]
        M = P - Q
        dm = M.mean(axis=0)
        mc = M - dm
        _, _, vt = np.linalg.svd(mc, full_matrices=False)
        pc1 = vt[0]
        cos = float(np.dot(unit(pc1), unit(dm)))
        if cos < 0:
            pc1, cos = -pc1, -cos
        snr = float(np.linalg.norm(dm) / (np.sqrt(0.5 * (P.var(axis=0).mean() + Q.var(axis=0).mean()) + 1e-12) * np.sqrt(D)))
        stats[l] = (cos, snr)

        if l < lo or l > hi:
            continue

        vm = unit(dm)
        vp = unit(pc1)

        qc = Q - Q.mean(axis=0, keepdims=True)
        _, _, qvt = np.linalg.svd(qc, full_matrices=False)
        U = qvt[:6]
        vb = unit(vp - U.T @ (U @ vp))

        pooled = np.vstack([P - P.mean(axis=0, keepdims=True), Q - Q.mean(axis=0, keepdims=True)])
        vl = unit(shrink_inv_mv(pooled, dm, alpha=0.35))

        w = np.sqrt(np.clip(mc.var(axis=0), 1e-8, None))
        mw = mc / w
        _, _, wvt = np.linalg.svd(mw, full_matrices=False)
        vw = unit(wvt[0] / w)
        if np.dot(vw, vm) < 0:
            vw = -vw

        methods["mean"][l] = vm.astype(np.float32)
        methods["pca"][l] = vp.astype(np.float32)
        methods["biproj"][l] = vb.astype(np.float32)
        methods["lda"][l] = vl.astype(np.float32)
        methods["wpca"][l] = vw.astype(np.float32)

    max_cos = max(stats[l][0] for l in range(lo, hi + 1)) + 1e-12
    print("layer  cos_mp    snr  cw")
    for l in range(lo, hi + 1):
        c, s = stats[l]
        cw = float((c / max_cos) ** 2)
        methods["pca_cw"][l] = (methods["pca"][l] * cw).astype(np.float32)
        methods["biproj_cw"][l] = (methods["biproj"][l] * cw).astype(np.float32)
        methods["lda_cw"][l] = (methods["lda"][l] * cw).astype(np.float32)
        print(f"L{l:02d}    {c:.4f}  {s:.3f}  {cw:.3f}")

    for name, dirs in methods.items():
        fp = out_dir / f"venus-v3-{name}.gguf"
        write_cvec_gguf(fp, dirs, model_hint="qwen4exp", layer_count=L)
        verify_cvec_gguf(fp, expected_layers=L, expected_embd=D)
        print(f"SAVED {fp}")

ap = argparse.ArgumentParser()
ap.add_argument("--pos-dir", default="/tmp/venus-dump-v3/pos")
ap.add_argument("--neg-dir", default="/tmp/venus-dump-v3/neg")
ap.add_argument("--out-dir", default="./models/agent-venus-35ba3b-q4km")
ap.add_argument("--layers", type=int, default=40)
ap.add_argument("--embd", type=int, default=2048)
a = ap.parse_args()
build_vectors(load_dir(a.pos_dir, a.layers, a.embd), load_dir(a.neg_dir, a.layers, a.embd), a.out_dir)
