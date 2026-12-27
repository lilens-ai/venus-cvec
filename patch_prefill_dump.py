#!/usr/bin/env python3
from pathlib import Path

p = Path("./Strata/engine/src/prefill/prefill.cpp")
src = p.read_text()
marker = (
    "                if (steered && !cv_fused)   // --control-vector-scaled\n"
    "                    strata::kernels::cvec_apply(m.R, l, T, D, nullptr, 0, nullptr, 0, false, m.cs);"
)
if "STRATA_CVEC_DUMP_DIR" in src:
    print("ALREADY PATCHED")
    raise SystemExit(0)
assert marker in src, "marker not found!"

hook = marker + r"""
                if (half == 1) {
                    static const char* const cvd = std::getenv("STRATA_CVEC_DUMP_DIR");
                    if (cvd != nullptr && cvd[0] != '\0' && !use_r16 && !r16_live && !fuse && T > 0) {
                        static int cvd_req = -1;
                        static int cvd_last_l = 999999;
                        static std::vector<float> cvd_host;
                        if ((int) l <= cvd_last_l) ++cvd_req;
                        cvd_last_l = (int) l;
                        cvd_host.resize((size_t) D);
                        cudaMemcpyAsync(cvd_host.data(), m.R + (size_t) (T - 1) * D, (size_t) D * sizeof(float),
                                        cudaMemcpyDeviceToHost, m.cs);
                        cudaStreamSynchronize(m.cs);
                        std::vector<float> avg((size_t) N, 0.0f);
                        for (int64_t c = 0; c < HC; ++c)
                            for (int64_t j = 0; j < N; ++j)
                                avg[(size_t) j] += cvd_host[(size_t) (c * N + j)];
                        const float inv_hc = 1.0f / (float) HC;
                        for (int64_t j = 0; j < N; ++j) avg[(size_t) j] *= inv_hc;
                        char fn[512];
                        std::snprintf(fn, sizeof(fn), "%s/req_%04d.f32", cvd, cvd_req);
                        if (std::FILE* fp = std::fopen(fn, l == 0 ? "wb" : "r+b")) {
                            std::fseek(fp, (long) (l * N * (int64_t) sizeof(float)), SEEK_SET);
                            std::fwrite(avg.data(), sizeof(float), (size_t) N, fp);
                            std::fclose(fp);
                            if (cvd_req == 0 && l == 39)
                                std::fprintf(stderr, "strata cvec_dump: wrote %s (40 x %lld)\n", fn, (long long) N);
                        }
                    }
                }"""
p.write_text(src.replace(marker, hook, 1))
print("PATCHED prefill.cpp OK")
