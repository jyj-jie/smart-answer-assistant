"""
题库加载与搜索验证：测试3行格式 + 模糊匹配 + 速度
"""
import os
import sys
import time
import tempfile
from pathlib import Path

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from question_bank import QuestionBank


def build_3line_txt(path, count=50):
    with open(path, "w", encoding="utf-8") as f:
        for i in range(1, count + 1):
            f.write(f"{i}、第{i}题 人工智能可以帮助保护野生动物，通过什么方式？\n")
            f.write(f"A 给动物打电话 B 分析相机陷阱照片识别动物 C 给动物发微信 D 随机猜测\n")
            f.write(f"答案：{chr(65 + (i % 4))}\n")


def test_load_3line():
    print("=" * 60)
    print("测试1：3行格式加载正确性")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "test_3line.txt")
        build_3line_txt(path, count=100)
        
        bank = QuestionBank()
        bank.load_from_file(path)
        
        assert bank.size() == 100, f"期望100题，实际{bank.size()}"
        print(f"  [OK] 加载正确：{bank.size()} 题")

        q = "第3题 人工智能可以帮助保护野生动物，通过什么方式？ A 给动物打电话 B 分析相机陷阱照片识别动物 C 给动物发微信 D 随机猜测"
        ans = bank.find_answer(q)
        assert ans is not None, "应命中精确匹配"
        print(f"  [OK] 精确匹配命中：{ans}")
    return True


def test_load_import_bank():
    print("=" * 60)
    print("测试2：加载真实 导入题库.txt")
    path = os.path.join(BASE_DIR, "导入题库.txt")
    if not os.path.exists(path):
        print("  [SKIP] 导入题库.txt 不存在，跳过")
        return True

    bank = QuestionBank()
    t0 = time.time()
    bank.load_from_file(path)
    elapsed = time.time() - t0

    print(f"  [OK] 加载了 {bank.size()} 题，耗时 {elapsed*1000:.1f}ms")

    if bank.size() < 10:
        print(f"  [FAIL] 题目数太少({bank.size()})，可能加载有误")
        return False

    sample = list(bank.questions.keys())[:2]
    for q in sample:
        ans = bank.find_answer(q)
        print(f"  精确匹配：{q[:60]}... -> {ans}")
        assert ans is not None, f"精确匹配失败: {q[:30]}"

    return True


def test_fuzzy_ocr_noise():
    print("=" * 60)
    print("测试3：OCR模糊匹配（模拟识别不全/错字）")
    path = os.path.join(BASE_DIR, "导入题库.txt")
    if not os.path.exists(path):
        print("  [SKIP] 导入题库.txt 不存在，跳过")
        return True

    bank = QuestionBank()
    bank.load_from_file(path)

    real_q = list(bank.questions.keys())[0]
    title_only = bank._extract_title_only(real_q)

    tests = [
        ("缺少选项(仅题干)", title_only, True),
        ("题干+部分选项", title_only + " A xxx B yyy", True),
        ("题干错字:帮助->帮忙", title_only.replace("帮助", "帮忙"), True),
        ("题干缺前2字", title_only[2:], True),
        ("题干缺前5字", title_only[5:], True),
        ("完全无关文本", "这是一段完全不相关的文字测试内容", False),
    ]

    hits = 0
    for label, query, expect_match in tests:
        t0 = time.time()
        ans = bank.find_answer(query)
        elapsed = time.time() - t0
        matched = ans is not None
        if matched:
            hits += 1
        status = "[HIT]" if matched else "[MISS]"
        expect_hint = "" if expect_match == matched else " (期望:%s)" % ("命中" if expect_match else "未命中")
        print(f"  {status} {label}：{query[:50]}... -> {ans} ({elapsed*1000:.1f}ms){expect_hint}")

    print(f"  命中率：{hits}/{len(tests)}")
    return True


def test_search_speed():
    print("=" * 60)
    print("测试4：搜索速度基准")
    path = os.path.join(BASE_DIR, "导入题库.txt")
    if not os.path.exists(path):
        print("  [SKIP] 导入题库.txt 不存在，跳过")
        return True

    bank = QuestionBank()
    bank.load_from_file(path)

    keys = list(bank.questions.keys())
    if len(keys) < 10:
        print("  题目太少，跳过速度测试")
        return True

    t0 = time.time()
    for key in keys[:20]:
        bank.find_answer(key)
    exact_time = time.time() - t0

    titles = [bank._extract_title_only(k) for k in keys[:20]]
    t0 = time.time()
    for title in titles:
        bank.find_answer(title)
    fuzzy_time = time.time() - t0

    print(f"  精确匹配 20题：{exact_time*1000:.1f}ms (avg {exact_time/20*1000:.1f}ms/题)")
    print(f"  模糊匹配 20题：{fuzzy_time*1000:.1f}ms (avg {fuzzy_time/20*1000:.1f}ms/题)")

    return True


def test_stress_accuracy():
    print("=" * 60)
    print("测试5：压力准确率 -- 对每道题用题干模糊搜索")
    path = os.path.join(BASE_DIR, "导入题库.txt")
    if not os.path.exists(path):
        print("  [SKIP] 导入题库.txt 不存在，跳过")
        return True

    bank = QuestionBank()
    bank.load_from_file(path)

    total = bank.size()
    if total == 0:
        print("  题库为空")
        return True

    hits = 0
    misses = []
    t0 = time.time()

    for key, expected in bank.questions.items():
        title = bank._extract_title_only(key)
        ans = bank.find_answer(title)
        if ans == expected:
            hits += 1
        else:
            misses.append((title[:50], expected, ans))

    elapsed = time.time() - t0

    accuracy = hits / total * 100 if total > 0 else 0
    print(f"  总题数：{total}")
    print(f"  命中：{hits}")
    print(f"  未命中：{len(misses)}")
    print(f"  准确率：{accuracy:.1f}%")
    print(f"  总耗时：{elapsed*1000:.1f}ms (avg {elapsed/total*1000:.1f}ms/题)")

    if misses:
        print("  未命中样本：")
        for q, exp, got in misses[:5]:
            print(f"    题干: {q}")
            print(f"    期望: {exp}, 实际: {got}")

    return accuracy >= 70


def main():
    results = []
    
    try:
        results.append(("3行格式加载", test_load_3line()))
    except Exception as e:
        print(f"  [EXCEPTION] {e}")
        results.append(("3行格式加载", False))

    try:
        results.append(("导入题库加载", test_load_import_bank()))
    except Exception as e:
        print(f"  [EXCEPTION] {e}")
        results.append(("导入题库加载", False))

    try:
        results.append(("OCR模糊匹配", test_fuzzy_ocr_noise()))
    except Exception as e:
        print(f"  [EXCEPTION] {e}")
        results.append(("OCR模糊匹配", False))

    try:
        results.append(("搜索速度", test_search_speed()))
    except Exception as e:
        print(f"  [EXCEPTION] {e}")
        results.append(("搜索速度", False))

    try:
        results.append(("压力准确率", test_stress_accuracy()))
    except Exception as e:
        print(f"  [EXCEPTION] {e}")
        results.append(("压力准确率", False))

    print("\n" + "=" * 60)
    print("测试结果汇总")
    for name, passed in results:
        status = "[PASS]" if passed else "[FAIL]"
        print(f"  {status}  {name}")

    all_pass = all(r[1] for r in results)
    print("=" * 60)
    return all_pass


if __name__ == "__main__":
    ok = main()
    sys.exit(0 if ok else 1)
