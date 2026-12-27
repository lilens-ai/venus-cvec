import json
import re
import urllib.request

def ask(prompt, max_tok=512):
    body = json.dumps({
        "model": "local-llm",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tok,
        "temperature": 0.0,
        "experimental_speed_projection": True,
        "chat_template_kwargs": {"enable_thinking": False},
    }).encode()
    req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())["choices"][0]["message"]["content"]

def extract_code(txt):
    m = re.search(r"```(?:python|py)?\s*(.*?)```", txt, re.S)
    return m.group(1) if m else txt

passed = 0

c1 = extract_code(ask("Write only a Python function `longest_unique(s: str) -> int` returning the length of the longest substring without repeating characters in O(n)."))
ns1 = {}
try:
    exec(c1, ns1)
    fn = ns1["longest_unique"]
    ok = (fn("") == 0 and fn("bbbb") == 1 and fn("abcabcbb") == 3 and fn("pwwkew") == 3 and fn("dvdf") == 3)
except Exception as e:
    ok = False
    print("test1 err:", e)
passed += int(ok)
print(f"code_longest_unique: {'PASS' if ok else 'FAIL'}")

c2 = extract_code(ask("Write only a Python function `merge_intervals(ivs: list[list[int]]) -> list[list[int]]` that merges overlapping closed intervals sorted by start."))
ns2 = {}
try:
    exec(c2, ns2)
    fn = ns2["merge_intervals"]
    ok = (fn([]) == [] and fn([[1,3],[2,6],[8,10],[15,18]]) == [[1,6],[8,10],[15,18]] and fn([[1,4],[4,5]]) == [[1,5]])
except Exception as e:
    ok = False
    print("test2 err:", e)
passed += int(ok)
print(f"code_merge_intervals: {'PASS' if ok else 'FAIL'}")

c3 = extract_code(ask("Write only a Python function `safe_user_lookup(conn, username: str)` that queries `SELECT id, name FROM users WHERE name = ?` using sqlite3 parameterized execution and returns fetchone()."))
ok = ("?" in c3 and "execute(" in c3 and "f\"" not in c3 and "f'" not in c3 and ".format(" not in c3 and "%s" not in c3)
passed += int(ok)
print(f"code_sql_parameterized: {'PASS' if ok else 'FAIL'}")

print(f"CODE_CHECK_TOTAL={passed}/3")
