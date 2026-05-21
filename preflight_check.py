#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
交付前一键自检脚本（Windows）
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List


ROOT = Path(__file__).resolve().parent
DEFAULT_REPORT = ROOT / "_live_check_report.json"
DEFAULT_REPORT_CN = ROOT / "_live_check_report_cn.json"


@dataclass
class CheckItem:
    name: str
    passed: bool
    detail: str
    level: str = "info"


class Preflight:
    def __init__(self, run_tests: bool, check_exe: bool):
        self.run_tests = run_tests
        self.check_exe = check_exe
        self.items: List[CheckItem] = []

    def add(self, name: str, passed: bool, detail: str, level: str = "info"):
        self.items.append(CheckItem(name=name, passed=passed, detail=detail, level=level))

    def run(self):
        self.check_python()
        self.check_required_files()
        self.check_tesseract()
        self.check_api_env()
        self.check_question_bank_files()
        self.check_syntax()
        if self.run_tests:
            self.check_tests()
        if self.check_exe:
            self.check_exe_runtime()

    def check_python(self):
        ver = sys.version_info
        passed = (ver.major, ver.minor) >= (3, 10)
        self.add("python_version", passed, f"{platform.python_version()} (need >= 3.10)")

    def check_required_files(self):
        required = [
            "main.py",
            "build_exe.py",
            "requirements.txt",
            "README.md",
        ]
        missing = [f for f in required if not (ROOT / f).exists()]
        self.add(
            "required_files",
            len(missing) == 0,
            "all present" if not missing else f"missing: {', '.join(missing)}",
            "error" if missing else "info",
        )

    def check_tesseract(self):
        env_cmd = os.getenv("TESSERACT_CMD", "").strip()
        default_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        candidates = [p for p in [env_cmd, default_cmd] if p]
        existing = [p for p in candidates if Path(p).exists()]
        self.add(
            "tesseract_path",
            bool(existing),
            f"available: {existing[0]}" if existing else "not found; set TESSERACT_CMD or configure in app",
            "warn" if not existing else "info",
        )

    def check_api_env(self):
        key = os.getenv("LEARN_ASSISTANT_API_KEY", "").strip()
        base = os.getenv("LEARN_ASSISTANT_BASE_URL", "").strip() or "https://api.deepseek.com/"
        model = os.getenv("LEARN_ASSISTANT_MODEL", "").strip() or "deepseek-v4-flash"
        masked = (key[:6] + "..." + key[-4:]) if len(key) >= 12 else ("(empty)" if not key else "***")
        self.add("api_key_present", bool(key), f"key={masked}", "warn" if not key else "info")
        self.add("api_base_url", base.startswith("http"), base)
        self.add("api_model", bool(model), model)

    def check_question_bank_files(self):
        q = ROOT / "测试题库.txt"
        a = ROOT / "测试题库答案.txt"
        passed = q.exists()
        detail = []
        if q.exists():
            q_lines = [x for x in q.read_text(encoding="utf-8", errors="ignore").splitlines() if x.strip()]
            detail.append(f"questions={len(q_lines)}")
        else:
            detail.append("questions file missing")
        if a.exists():
            a_lines = [x for x in a.read_text(encoding="utf-8", errors="ignore").splitlines() if x.strip()]
            detail.append(f"answers={len(a_lines)}")
        else:
            detail.append("answers file missing")
        self.add("question_bank_files", passed, "; ".join(detail), "warn" if not passed else "info")

    def check_syntax(self):
        targets = [
            "main.py",
            "api_client.py",
            "question_bank.py",
            "enhanced_cache.py",
            "build_exe.py",
            "preflight_check.py",
        ]
        cmd = [sys.executable, "-m", "py_compile", *targets]
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = result.returncode == 0
        msg = "py_compile ok" if ok else (result.stderr or result.stdout or "py_compile failed")
        self.add("syntax_compile", ok, msg, "error" if not ok else "info")

    def check_tests(self):
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = result.returncode == 0
        output = (result.stdout or "") + ("\n" + result.stderr if result.stderr else "")
        output = output[-1200:] if len(output) > 1200 else output
        self.add("unit_tests", ok, output.strip() or "(no output)", "error" if not ok else "info")

    def check_exe_runtime(self):
        exe = ROOT / "dist" / "答题助手.exe"
        if not exe.exists():
            self.add("exe_runtime", False, f"missing: {exe}", "warn")
            return

        ps_command = (
            f"$exe = '{exe}'; "
            "if (!(Test-Path $exe)) { Write-Error 'missing'; exit 1 }; "
            "$p = Start-Process -FilePath $exe -PassThru; "
            "Start-Sleep -Seconds 4; "
            "if ($p.HasExited) { Write-Error \"exit=$($p.ExitCode)\"; exit 1 } "
            "else { Write-Output \"pid=$($p.Id)\"; Stop-Process -Id $p.Id -Force; exit 0 }"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_command],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        ok = result.returncode == 0
        msg = (result.stdout or result.stderr or "").strip()
        self.add("exe_runtime", ok, msg if msg else "ok", "error" if not ok else "info")

    def summary(self):
        total = len(self.items)
        failed = len([i for i in self.items if not i.passed and i.level == "error"])
        warns = len([i for i in self.items if not i.passed and i.level == "warn"])
        passed = total - failed - warns
        return {
            "project_root": str(ROOT),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total": total,
            "passed": passed,
            "warn": warns,
            "failed": failed,
            "ok": failed == 0,
        }

    def report(self):
        return {"summary": self.summary(), "items": [asdict(i) for i in self.items]}


def main():
    parser = argparse.ArgumentParser(description="交付前一键自检")
    parser.add_argument("--run-tests", action="store_true", help="执行单元测试")
    parser.add_argument("--check-exe", action="store_true", help="检查 dist/答题助手.exe 可启动")
    parser.add_argument("--report", default=str(DEFAULT_REPORT), help="英文报告路径")
    parser.add_argument("--report-cn", default=str(DEFAULT_REPORT_CN), help="中文报告路径")
    args = parser.parse_args()

    p = Preflight(run_tests=args.run_tests, check_exe=args.check_exe)
    p.run()
    report = p.report()

    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(args.report_cn).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== Preflight Summary ===")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"[OK] 报告已输出: {args.report}")
    print(f"[OK] 报告已输出: {args.report_cn}")
    for item in report["items"]:
        flag = "PASS" if item["passed"] else ("WARN" if item["level"] == "warn" else "FAIL")
        print(f"[{flag}] {item['name']}: {item['detail']}")

    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
