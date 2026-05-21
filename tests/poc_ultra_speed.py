import sys
import os
import re
import time
import json
import requests
import threading
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api_client import QAClient

def stream_answer_poc(api_key, base_url, model, question, timeout=5.0):
    """
    PoC: 监控 reasoning_content 流并尝试提前提取答案
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 1.0,
        "max_tokens": 128,
        "stream": True,
        "messages": [
            {"role": "system", "content": "你是一个答题助手。请通过思考给出正确答案。如果确定了答案，请在最后或思考中明确说明'故选X'。"},
            {"role": "user", "content": question},
        ],
    }
    
    url = base_url.strip().rstrip("/")
    if not url.lower().endswith("/v1"):
        url += "/v1"
    url += "/chat/completions"
    
    start_ts = time.time()
    full_reasoning = ""
    full_content = ""
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=timeout, stream=True)
        response.raise_for_status()
        
        for line in response.iter_lines():
            if not line:
                continue
            line = line.decode("utf-8")
            if line.startswith("data: "):
                if line.strip() == "data: [DONE]":
                    break
                try:
                    data = json.loads(line[6:])
                    delta = data.get("choices", [{}])[0].get("delta", {})
                    
                    # 同时累积内容和推理
                    rc = delta.get("reasoning_content", "")
                    if rc:
                        full_reasoning += rc
                        # 在推理流中尝试实时提取
                        ans = QAClient._extract_from_reasoning_strict(full_reasoning)
                        if ans:
                            response.close()
                            return ans, time.time() - start_ts
                    
                    c = delta.get("content", "")
                    if c:
                        full_content += c
                        ans = QAClient._extract_from_content_strict(full_content)
                        if ans:
                            response.close()
                            return ans, time.time() - start_ts
                except:
                    continue
        return "", time.time() - start_ts
    except Exception as e:
        return f"Error: {e}", time.time() - start_ts

def run_poc_benchmark():
    load_dotenv()
    api_key = os.getenv("LEARN_ASSISTANT_API_KEY")
    base_url = os.getenv("LEARN_ASSISTANT_BASE_URL", "https://api.moonshot.cn")
    model = os.getenv("LEARN_ASSISTANT_MODEL", "kimi-k2.5")
    
    if not api_key:
        print("Error: API Key not found.")
        return

    bank_file = ROOT / "测试题库.txt"
    questions = []
    if bank_file.exists():
        for line in bank_file.read_text(encoding="utf-8").splitlines():
            q = re.sub(r"^\d+\s*[\.\、]\s*", "", line.strip())
            if q: questions.append(q)
    
    if not questions:
        print("Error: Bank file empty.")
        return

    print(f"=== PoC 流式早停测试 (6题 x 2次) ===")
    results = []
    total_time = 0
    success_count = 0
    
    test_qs = questions[:6]
    for i, q in enumerate(test_qs):
        for run in range(2):
            ans, duration = stream_answer_poc(api_key, base_url, model, q)
            is_valid = len(ans) == 1 and ans in "ABCD"
            print(f"[题{i+1}-轮{run+1}] 结果: {ans:10} 耗时: {duration:.2f}s {'[OK]' if is_valid else '[FAIL]'}")
            if is_valid:
                success_count += 1
            total_time += duration
            results.append({"q": q, "ans": ans, "time": duration, "valid": is_valid})

    print(f"\n=== 统计报告 ===")
    print(f"平均耗时: {total_time / (len(test_qs)*2):.2f}s")
    print(f"非空率: {success_count / (len(test_qs)*2):.2%}")
    
    with open(ROOT / "records" / "api_poc_streaming_result.json", "w", encoding="utf-8") as f:
        json.dump({"summary": {"avg_time": total_time/12, "non_empty_rate": success_count/12}, "items": results}, f, indent=2)

if __name__ == "__main__":
    run_poc_benchmark()
