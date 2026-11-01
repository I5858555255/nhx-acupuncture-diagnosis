import json, os, urllib.request

API = "https://api.deepseek.com/chat/completions"
BUNDLE = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis\_blind_bundle_out\blind_v20_2_baseline_bundle"
prompt = open(os.path.join(BUNDLE, "prompts", "S1_01_66_01.txt"), encoding="utf-8").read()
prompt_a = prompt + "\n\n== 附加指令（本次盲法要求）==\n只输出一个 JSON 对象，不要 markdown 代码围栏，不要任何 JSON 之外的文字。"

def call(extra, p):
    body = {"model": "deepseek-flash", "messages": [{"role": "user", "content": p}],
            "max_tokens": 8192, "temperature": 0, "reasoning_effort": "low"}
    body.update(extra)
    req = urllib.request.Request(API, data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            j = json.loads(r.read().decode("utf-8"))
        c = j["choices"][0]["message"]
        return (c.get("content") or "", j.get("usage") or {})
    except Exception as e:
        return ("ERR: " + str(e), {})

content_a, usage_a = call({"response_format": {"type": "json_object"}}, prompt_a)
print("A len =", len(content_a))
print("A reasoning =", usage_a.get("completion_tokens_details", {}).get("reasoning_tokens"))
print("A head 200:", repr(content_a[:200]))
print("A tail 200:", repr(content_a[-200:]))
