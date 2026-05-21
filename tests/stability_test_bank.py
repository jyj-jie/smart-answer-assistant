#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
使用测试题库做 API 稳定性压测（真实调用）。
"""

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api_client import QAClient  # noqa: E402


def _load_questions(file_path: Path):
    questions = []
    for raw in file_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line:
            continue
        # 支持 "1、xxx" / "1.xxx" / "1 xxx"
        line = re.sub(r"^\d+\s*[\.\、]\s*", "", line)
        questions.append(line)
    return questions


def _build_client(args):
    config = {
        "choice_fast_enabled": args.choice_fast_enabled,
        "choice_retry_enabled": args.choice_retry_enabled,
        "choice_first_tokens": args.choice_first_tokens,
        "choice_second_tokens": args.choice_second_tokens,
        "choice_first_timeout": args.choice_first_timeout,
        "choice_second_timeout": args.choice_second_timeout,
        "general_tokens": args.general_tokens,
        "general_timeout": args.general_timeout,
        "choice_temperature": args.choice_temperature,
        "general_temperature": args.general_temperature,
    }
    return QAClient(config=config)


def _load_answer_key(file_path: Path):
    """读取标准答案：支持 `1. B` / `1、B` / `1 B`。"""
    if not file_path.exists():
        return {}
    mapping = {}
    for raw in file_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^\s*(\d+)\s*[\.\、\s:：-]*\s*([A-Da-dＡ-Ｄ])\b", line)
        if not m:
            continue
        idx = int(m.group(1))
        ans = m.group(2).upper().translate(str.maketrans("ＡＢＣＤ", "ABCD"))
        mapping[idx] = ans
    return mapping


def _extract_choice_letter(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    m = re.search(r"\b([A-Da-d])\b", s)
    if not m:
        m = re.search(r"([Ａ-Ｄ])", s)
    if not m:
        return ""
    return m.group(1).upper().translate(str.maketrans("ＡＢＣＤ", "ABCD"))


def _run_single_question(client: QAClient, question: str, runs: int):
    answers = []
    errors = []
    for _ in range(runs):
        try:
            ans = (client.answer(question) or "").strip()
            answers.append(ans)
        except Exception as exc:
            answers.append("")
            errors.append(str(exc))
    return answers, errors


def main():
    parser = argparse.ArgumentParser(description="测试题库 API 稳定性压测")
    parser.add_argument("--bank", default=str(ROOT / "测试题库.txt"), help="测试题库路径")
    parser.add_argument(
        "--answer-key",
        default=str(ROOT / "测试题库答案.txt"),
        help="标准答案文件路径（每行格式如：1. B）",
    )
    parser.add_argument("--runs", type=int, default=5, help="每题重复调用次数")
    parser.add_argument("--report", default=str(ROOT / "records" / "api_stability_report.json"), help="报告输出路径")
    parser.add_argument("--start-index", type=int, default=1, help="起始题号（从1开始）")
    parser.add_argument("--max-questions", type=int, default=0, help="最多测试题数，0表示全部")
    parser.add_argument("--choice-fast-enabled", action="store_true", default=True)
    parser.add_argument("--choice-retry-enabled", action="store_true", default=True)
    parser.add_argument("--disable-choice-fast", action="store_true", help="关闭选择题极速首发")
    parser.add_argument("--disable-choice-retry", action="store_true", help="关闭选择题补偿请求")
    parser.add_argument("--choice-first-tokens", type=int, default=QAClient.DEFAULT_TUNING["choice_first_tokens"])
    parser.add_argument("--choice-second-tokens", type=int, default=QAClient.DEFAULT_TUNING["choice_second_tokens"])
    parser.add_argument("--choice-first-timeout", type=float, default=QAClient.DEFAULT_TUNING["choice_first_timeout"])
    parser.add_argument("--choice-second-timeout", type=float, default=QAClient.DEFAULT_TUNING["choice_second_timeout"])
    parser.add_argument("--general-tokens", type=int, default=QAClient.DEFAULT_TUNING["general_tokens"])
    parser.add_argument("--general-timeout", type=float, default=QAClient.DEFAULT_TUNING["general_timeout"])
    parser.add_argument("--choice-temperature", type=float, default=QAClient.DEFAULT_TUNING["choice_temperature"])
    parser.add_argument("--general-temperature", type=float, default=QAClient.DEFAULT_TUNING["general_temperature"])
    args = parser.parse_args()
    if args.disable_choice_fast:
        args.choice_fast_enabled = False
    if args.disable_choice_retry:
        args.choice_retry_enabled = False

    load_dotenv(override=False)

    if args.runs < 2:
        print("[ERROR] --runs 必须 >= 2")
        return 2

    bank_path = Path(args.bank)
    if not bank_path.exists():
        print(f"[ERROR] 测试题库不存在: {bank_path}")
        return 2

    if not os.getenv("LEARN_ASSISTANT_API_KEY"):
        print("[ERROR] 缺少 LEARN_ASSISTANT_API_KEY，无法执行真实 API 压测。")
        return 2

    questions = _load_questions(bank_path)
    if not questions:
        print("[ERROR] 测试题库为空。")
        return 2

    start = max(1, args.start_index)
    selected = questions[start - 1 :]
    if args.max_questions > 0:
        selected = selected[: args.max_questions]
    if not selected:
        print("[ERROR] 题目范围为空，请检查 --start-index / --max-questions 参数。")
        return 2

    client = _build_client(args)
    answer_key = _load_answer_key(Path(args.answer_key))
    started = time.time()
    results = []

    print(
        f"[INFO] 开始压测：题目数={len(selected)} runs={args.runs} "
        f"fast={args.choice_fast_enabled} retry={args.choice_retry_enabled}"
    )

    for local_idx, q in enumerate(selected, start=1):
        idx = start + local_idx - 1
        print(f"[{local_idx}/{len(selected)}] 正在处理题号 {idx}...", end="", flush=True)
        start_q = time.time()
        answers, errors = _run_single_question(client, q, args.runs)
        duration = time.time() - start_q
        
        non_empty = [a for a in answers if a]
        counts = Counter(non_empty)
        major_answer = counts.most_common(1)[0][0] if counts else ""
        major_count = counts[major_answer] if major_answer else 0
        consistency = (major_count / len(non_empty)) if non_empty else 0.0
        expected_answer = answer_key.get(idx, "")
        major_letter = _extract_choice_letter(major_answer)
        major_correct = bool(expected_answer) and (major_letter == expected_answer)
        call_letters = [_extract_choice_letter(a) for a in answers]
        correct_calls = (
            sum(1 for letter in call_letters if letter and expected_answer and letter == expected_answer)
            if expected_answer
            else None
        )

        results.append(
            {
                "index": idx,
                "question": q,
                "answers": answers,
                "non_empty_count": len(non_empty),
                "major_answer": major_answer,
                "major_count": major_count,
                "consistency": round(consistency, 4),
                "error_count": len(errors),
                "expected_answer": expected_answer,
                "major_correct": major_correct,
                "correct_calls": correct_calls,
            }
        )
        print(
            f" 完成！ 耗时={duration:.2f}s non_empty={len(non_empty)}/{args.runs} "
            f"major={major_answer or '-'} consistency={consistency:.2%}"
            + (
                f" expected={expected_answer} major_correct={'Y' if major_correct else 'N'}"
                if expected_answer
                else ""
            )
        )

    elapsed = time.time() - started
    total_calls = len(selected) * args.runs
    total_non_empty = sum(r["non_empty_count"] for r in results)
    avg_consistency = (
        sum(r["consistency"] for r in results if r["non_empty_count"] > 0)
        / max(1, len([r for r in results if r["non_empty_count"] > 0]))
    )
    evaluated_items = [r for r in results if r.get("expected_answer")]
    major_accuracy = (
        sum(1 for r in evaluated_items if r.get("major_correct")) / len(evaluated_items)
        if evaluated_items
        else None
    )
    call_accuracy = None
    if evaluated_items:
        total_eval_calls = len(evaluated_items) * args.runs
        total_correct_calls = sum(int(r.get("correct_calls") or 0) for r in evaluated_items)
        call_accuracy = total_correct_calls / total_eval_calls if total_eval_calls > 0 else None

    summary = {
        "bank_path": str(bank_path),
        "answer_key_path": str(args.answer_key),
        "question_count": len(selected),
        "runs_per_question": args.runs,
        "total_calls": total_calls,
        "total_non_empty": total_non_empty,
        "non_empty_rate": round(total_non_empty / total_calls, 4),
        "avg_consistency": round(avg_consistency, 4),
        "evaluated_questions": len(evaluated_items),
        "major_accuracy": round(major_accuracy, 4) if major_accuracy is not None else None,
        "call_accuracy": round(call_accuracy, 4) if call_accuracy is not None else None,
        "elapsed_seconds": round(elapsed, 2),
        "tuning": {
            "choice_fast_enabled": args.choice_fast_enabled,
            "choice_retry_enabled": args.choice_retry_enabled,
            "choice_first_tokens": args.choice_first_tokens,
            "choice_second_tokens": args.choice_second_tokens,
            "choice_first_timeout": args.choice_first_timeout,
            "choice_second_timeout": args.choice_second_timeout,
            "general_tokens": args.general_tokens,
            "general_timeout": args.general_timeout,
            "choice_temperature": args.choice_temperature,
            "general_temperature": args.general_temperature,
        },
    }

    report = {"summary": summary, "items": results}
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== 稳定性报告 ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"[OK] 报告已输出: {report_path}")

    # 严格门槛：空结果率低、同题一致性高；有标准答案时增加准确率门槛
    if summary["non_empty_rate"] < 0.95 or summary["avg_consistency"] < 0.80:
        print("[FAIL] 稳定性未达标，请继续调参。")
        return 1
    if summary["major_accuracy"] is not None and summary["major_accuracy"] < 0.85:
        print("[FAIL] 准确率未达标，请继续调参。")
        return 1

    print("[PASS] 稳定性达标。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
