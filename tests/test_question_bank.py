import tempfile
import unittest
from pathlib import Path

from question_bank import QuestionBank


class QuestionBankTests(unittest.TestCase):
    def _build_txt_bank(self, content: str) -> str:
        tmp = tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False)
        tmp.write(content)
        tmp.flush()
        tmp.close()
        self.addCleanup(lambda: Path(tmp.name).unlink(missing_ok=True))
        return tmp.name

    def test_find_answer_should_hit_exact_match(self):
        path = self._build_txt_bank("1+1等于几？\n答案：B\n\n太阳从哪边升起？\n答案：东")
        bank = QuestionBank()
        bank.load_from_file(path)

        self.assertEqual(bank.find_answer("1+1等于几？"), "答案：B")

    def test_find_answer_should_cache_hit_and_miss(self):
        path = self._build_txt_bank("我国首都是哪里？\n答案：北京")
        bank = QuestionBank()
        bank.load_from_file(path)

        self.assertEqual(bank.find_answer("我国首都是哪里？"), "答案：北京")
        self.assertEqual(bank.find_answer("我国首都是哪里？"), "答案：北京")
        self.assertIsNone(bank.find_answer("这是一道不存在的题目"))
        self.assertIsNone(bank.find_answer("这是一道不存在的题目"))

    def test_fuzzy_find_should_keep_full_scan_fallback(self):
        path = self._build_txt_bank("Python中list是否可变？\n答案：可变")
        bank = QuestionBank()
        bank.load_from_file(path)

        noisy = "Python中list是不是可变？"
        self.assertEqual(bank.find_answer(noisy), "答案：可变")

    def test_load_txt_should_support_no_blank_line_pair_format(self):
        path = self._build_txt_bank("第一题？\n答案：A\n第二题？\n答案：B")
        bank = QuestionBank()
        bank.load_from_file(path)

        self.assertEqual(bank.size(), 2)
        self.assertEqual(bank.find_answer("第一题？"), "答案：A")
        self.assertEqual(bank.find_answer("第二题？"), "答案：B")

    def test_load_txt_should_support_separate_answer_key_file(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            q_path = Path(tmp_dir) / "测试题库.txt"
            a_path = Path(tmp_dir) / "测试题库答案.txt"
            q_path.write_text(
                "1、第一题 A.甲 B.乙 C.丙 D.丁\n2、第二题 A.甲 B.乙 C.丙 D.丁\n",
                encoding="utf-8",
            )
            a_path.write_text("1. B\n2. D\n", encoding="utf-8")

            bank = QuestionBank()
            bank.load_from_file(str(q_path))
            self.assertEqual(bank.size(), 2)
            self.assertEqual(bank.find_answer("第一题 A.甲 B.乙 C.丙 D.丁"), "答案：B")
            self.assertEqual(bank.find_answer("第二题 A.甲 B.乙 C.丙 D.丁"), "答案：D")


if __name__ == "__main__":
    unittest.main()
