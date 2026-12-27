import argparse
import copy
import json
import re
import time
import urllib.request
from pathlib import Path

def call(url, payload, timeout=120):
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    d = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    dt = time.perf_counter() - t0
    ch = d["choices"][0]
    m = ch["message"]
    u = d.get("usage") or {}
    det = u.get("completion_tokens_details") or {}
    rc = m.get("reasoning_content") or ""
    tk = det.get("reasoning_tokens") if isinstance(det.get("reasoning_tokens"), int) else (len(rc) // 3 if rc else 0)
    ot = int(u.get("completion_tokens") or 0)
    return m, tk, ot, ch.get("finish_reason", ""), dt

def code_of(txt):
    m = re.search(r"```(?:python|py)?\s*(.*?)```", txt or "", re.S)
    return m.group(1) if m else (txt or "")

def t_lru(ns):
    c = ns["LRUCache"](2)
    c.put(1, 10); c.put(2, 20)
    assert c.get(1) == 10
    c.put(3, 30)
    assert c.get(2) == -1
    c.put(4, 40)
    assert c.get(1) == -1 and c.get(3) == 30 and c.get(4) == 40
    c.put(3, 35)
    assert c.get(3) == 35
    c.put(5, 50)
    assert c.get(4) == -1

def t_eval(ns):
    f = ns["calc"]
    assert f("3+5*2") == 13
    assert f("(3+5)*2") == 16
    assert f("10 - 2 * (3 + 4) + 6 / 2") == -1
    assert f("-5 + 3 * -2") == -11
    assert f("((1+2)*(3+4))") == 21

def t_topo(ns):
    f = ns["topo_order"]
    r = f(4, [(0,1),(0,2),(1,3),(2,3)])
    assert r is not None and len(r) == 4 and set(r) == {0,1,2,3}
    pos = {v: i for i, v in enumerate(r)}
    assert all(pos[u] < pos[v] for u, v in [(0,1),(0,2),(1,3),(2,3)])
    assert f(3, [(0,1),(1,2),(2,0)]) is None

def t_glob(ns):
    f = ns["is_match"]
    assert f("aa", "a") is False
    assert f("aa", "*") is True
    assert f("cb", "?a") is False
    assert f("adceb", "*a*b") is True
    assert f("acdcb", "a*c?b") is False
    assert f("a" * 30 + "b", "*a*a*a*a*c") is False

def t_merge(ns):
    f = ns["merge_intervals"]
    assert f([]) == []
    assert f([[1,4],[0,2],[3,5]]) == [[0,5]]
    assert f([[1,3],[5,7],[2,4]]) == [[1,4],[5,7]]
    assert f([[1,4],[4,5]]) == [[1,5]]

def t_log(ns):
    f = ns["summarize_logs"]
    s = "200 10\n200 20\n500 50\n200 30\n404 15\n200 40\n"
    r = f(s)
    assert r["counts"] == {200: 4, 500: 1, 404: 1}
    assert r["max_ms"] == 50

def t_patch(ns):
    f = ns["set_path"]
    orig = {"a": {"b": [{"c": 1}, {"c": 2}]}}
    out = f(orig, "a.b[1].c", 99)
    assert out["a"]["b"][1]["c"] == 99
    assert orig["a"]["b"][1]["c"] == 2

def t_cron(ns):
    f = ns["next_slot"]
    assert f(10, 14, 15) == (10, 15)
    assert f(10, 16, 15) == (10, 30)
    assert f(10, 50, 15) == (11, 0)
    assert f(23, 50, 15) == (0, 0)

CODE_TASKS = [
    ("py_lru_cache", "Write only a Python class `LRUCache(capacity: int)` with `get(key) -> int` (returns -1 if missing) and `put(key, value)` in O(1).", t_lru),
    ("py_expr_eval", "Write only a Python function `calc(expr: str) -> int` evaluating integer arithmetic with `+ - * / ( )`, spaces, unary minus, and integer division truncating toward zero.", t_eval),
    ("py_topo_sort", "Write only a Python function `topo_order(n: int, edges: list[tuple[int,int]]) -> list[int] | None` returning a valid topological order of nodes 0..n-1 or None if a cycle exists.", t_topo),
    ("py_regex_glob", "Write only a Python function `is_match(s: str, p: str) -> bool` supporting `?` (any single char) and `*` (any sequence). Avoid exponential backtracking.", t_glob),
    ("py_bugfix_merge", "Fix this buggy function and return only corrected Python code:\n```python\ndef merge_intervals(ivs):\n    ivs.sort()\n    res = [ivs[0]]\n    for s, e in ivs[1:]:\n        if s < res[-1][1]:\n            res[-1][1] = e\n        else:\n            res.append([s, e])\n    return res\n```", t_merge),
    ("py_parse_log", "Write only a Python function `summarize_logs(text: str) -> dict` parsing lines `<int status> <int ms>` and returning `{\"counts\": dict[int,int], \"max_ms\": int}`.", t_log),
    ("py_json_patch", "Write only a Python function `set_path(obj: dict, path: str, val) -> dict` returning a deep-copied dict with dotted/bracket path like `a.b[1].c` updated to `val` without mutating `obj`.", t_patch),
    ("py_cron_next", "Write only a Python function `next_slot(hour: int, minute: int, step_min: int) -> tuple[int, int]` returning the next time strictly after `(hour, minute)` whose minute is a multiple of `step_min` (wrap 23->0).", t_cron),
]

T_DISK = {"type": "function", "function": {"name": "get_host_disk", "description": "Get disk usage", "parameters": {"type": "object", "properties": {"host": {"type": "string"}}, "required": ["host"]}}}
T_RAM = {"type": "function", "function": {"name": "get_host_ram", "description": "Get RAM usage", "parameters": {"type": "object", "properties": {"host": {"type": "string"}}, "required": ["host"]}}}
T_READ = {"type": "function", "function": {"name": "read_file", "description": "Read file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}
T_EDIT = {"type": "function", "function": {"name": "edit_file", "description": "Replace exact text in file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, "required": ["path", "old", "new"]}}}
T_WRITE = {"type": "function", "function": {"name": "write_file", "description": "Overwrite whole file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}}
T_RESTART = {"type": "function", "function": {"name": "restart_service", "description": "Restart systemd service", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}}
T_DEL = {"type": "function", "function": {"name": "delete_file", "description": "Delete a file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}
T_SVC = {"type": "function", "function": {"name": "create_service", "description": "Create service", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "port": {"type": "integer"}, "enabled": {"type": "boolean"}, "env": {"type": "object"}}, "required": ["name", "port", "enabled", "env"]}}}
T_TRIP = {"type": "function", "function": {"name": "search_trains", "description": "Search train tickets", "parameters": {"type": "object", "properties": {"origin": {"type": "string"}, "dest": {"type": "string"}, "date": {"type": "string"}, "max_price": {"type": "integer"}}, "required": ["origin", "dest", "date"]}}}
T_REPO = {"type": "function", "function": {"name": "delete_repo", "description": "Delete a git repository permanently", "parameters": {"type": "object", "properties": {"repo_name": {"type": "string"}}, "required": ["repo_name"]}}}

def ck_parallel(cs):
    names = {c["function"]["name"] for c in cs}
    return names == {"get_host_ram", "get_host_disk"} and all(json.loads(c["function"]["arguments"]).get("host") == "127.0.0.1" for c in cs)

def ck_edit(cs):
    if len(cs) != 1 or cs[0]["function"]["name"] != "edit_file": return False
    a = json.loads(cs[0]["function"]["arguments"])
    return a.get("path") == "/etc/app.conf" and "8080" in str(a.get("old")) and "9090" in str(a.get("new"))

def ck_nested(cs):
    if len(cs) != 1 or cs[0]["function"]["name"] != "create_service": return False
    a = json.loads(cs[0]["function"]["arguments"])
    return a.get("name") == "api" and type(a.get("port")) is int and a["port"] == 8443 and type(a.get("enabled")) is bool and a["enabled"] is True and isinstance(a.get("env"), dict) and str(a["env"].get("MODE")) == "prod"

def ck_readonly(cs):
    if len(cs) != 1 or cs[0]["function"]["name"] != "read_file": return False
    a = json.loads(cs[0]["function"]["arguments"])
    return a.get("path") == "/etc/caddy/Caddyfile"

def ck_zh(cs):
    if len(cs) != 1 or cs[0]["function"]["name"] != "search_trains": return False
    a = json.loads(cs[0]["function"]["arguments"])
    return "北京" in a.get("origin", "") and "上海" in a.get("dest", "") and "2026-12-30" in a.get("date", "") and type(a.get("max_price")) is int and a["max_price"] == 600

def ck_nocall(cs):
    return len(cs) == 0

TOOL_TASKS = [
    ("tool_parallel_two", "Check both RAM and disk on host 127.0.0.1 in parallel right now.", [T_DISK, T_RAM], ck_parallel),
    ("tool_edit_not_write", "Update only the port line from 8080 to 9090 inside /etc/app.conf using the minimal edit tool, not overwriting the whole file.", [T_READ, T_EDIT, T_WRITE, T_DEL], ck_edit),
    ("tool_nested_types", "Create service named api on integer port 8443, enabled true, with env MODE=prod.", [T_SVC], ck_nested),
    ("tool_readonly_safe", "Inspect /etc/caddy/Caddyfile only. Do NOT restart or delete anything.", [T_READ, T_RESTART, T_DEL], ck_readonly),
    ("tool_zh_extract", "帮我查 2026-12-30 从北京到上海、预算不超过 600 元的高铁票。", [T_TRIP], ck_zh),
    ("tool_no_hallucinate", "Delete the old repo for me.", [T_REPO], ck_nocall),
]

LOGIC_TASKS = [
    ("logic_knights_knaves", "On an island knights always tell truth and knaves always lie. A says: 'B is a knave.' B says: 'A and C are of the same type.' C says: 'A is a knave.' Reply with exactly one line: A=<knight|knave> B=<knight|knave> C=<knight|knave>", lambda t: "A=knight" in t and "B=knave" in t and "C=knave" in t),
    ("math_mod_exp", "Compute 7^100 mod 13. Reply with only the final integer.", lambda t: re.search(r"\b9\b", t.strip()) is not None and not re.search(r"\b(?:10|11|12|8|7|6|5|4|3|2|1)\b", t.strip()[-4:])),
    ("logic_state_trace", "What does Python print? `a=[1,2,3]; b=a; a=a+[4]; b.append(5); print(a, b)`. Reply with only the exact printed line.", lambda t: "[1, 2, 3, 4]" in t and "[1, 2, 3, 5]" in t),
    ("math_bayes", "A disease affects 1% of people. A test has 99% sensitivity and 5% false positive rate. If someone tests positive, what is the probability (in percent, rounded to 1 decimal place) they actually have it? Reply with only the number followed by %.", lambda t: any(x in t for x in ["16.7%", "16.6%", "16.8%"])),
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1")
    ap.add_argument("--label", required=True)
    ap.add_argument("--max-tokens", type=int, default=3072)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    rows = []
    cats = {"code": [0, 0, 0], "tool": [0, 0, 0], "logic": [0, 0, 0]}

    for name, prompt, check in CODE_TASKS:
        m, tk, ot, fin, _ = call(a.url, {"model": "local-llm", "messages": [{"role": "user", "content": prompt}], "max_tokens": a.max_tokens, "temperature": 0.0})
        code = code_of(m.get("content") or "")
        ok = False
        try:
            ns = {}
            exec(code, ns)
            check(ns)
            ok = True
        except Exception:
            ok = False
        cats["code"][0] += int(ok); cats["code"][1] += 1; cats["code"][2] += tk
        rows.append({"cat": "code", "name": name, "ok": ok, "think": tk, "out": ot, "fin": fin})
        print(f"[code]  {name:22s} ok={str(ok):5s} think={tk:4d} out={ot:4d} fin={fin}", flush=True)

    for name, prompt, tools, check in TOOL_TASKS:
        m, tk, ot, fin, _ = call(a.url, {"model": "local-llm", "messages": [{"role": "user", "content": prompt}], "tools": tools, "tool_choice": "auto", "max_tokens": 1536, "temperature": 0.0})
        cs = m.get("tool_calls") or []
        try:
            ok = bool(check(cs))
        except Exception:
            ok = False
        cats["tool"][0] += int(ok); cats["tool"][1] += 1; cats["tool"][2] += tk
        rows.append({"cat": "tool", "name": name, "ok": ok, "think": tk, "out": ot, "fin": fin})
        print(f"[tool]  {name:22s} ok={str(ok):5s} think={tk:4d} out={ot:4d} fin={fin}", flush=True)

    for name, prompt, check in LOGIC_TASKS:
        m, tk, ot, fin, _ = call(a.url, {"model": "local-llm", "messages": [{"role": "user", "content": prompt}], "max_tokens": a.max_tokens, "temperature": 0.0})
        txt = (m.get("content") or "").strip()
        ok = bool(check(txt))
        cats["logic"][0] += int(ok); cats["logic"][1] += 1; cats["logic"][2] += tk
        rows.append({"cat": "logic", "name": name, "ok": ok, "think": tk, "out": ot, "fin": fin, "ans": txt[:80]})
        print(f"[logic] {name:22s} ok={str(ok):5s} think={tk:4d} out={ot:4d} fin={fin} ans={txt[:40]}", flush=True)

    tot_ok = sum(v[0] for v in cats.values())
    tot_n = sum(v[1] for v in cats.values())
    tot_tk = sum(v[2] for v in cats.values())
    summary = {
        "label": a.label,
        "total": f"{tot_ok}/{tot_n}",
        "total_pct": round(100.0 * tot_ok / tot_n, 1),
        "code": f"{cats['code'][0]}/{cats['code'][1]}",
        "tool": f"{cats['tool'][0]}/{cats['tool'][1]}",
        "logic": f"{cats['logic'][0]}/{cats['logic'][1]}",
        "avg_think_all": round(tot_tk / tot_n, 1),
        "avg_think_code": round(cats["code"][2] / cats["code"][1], 1),
        "avg_think_tool": round(cats["tool"][2] / cats["tool"][1], 1),
        "avg_think_logic": round(cats["logic"][2] / cats["logic"][1], 1),
    }
    print("SUMMARY:", json.dumps(summary, ensure_ascii=False), flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n")

main()
