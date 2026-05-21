import unittest

from answer_predictor import predict_choice_answer


class AnswerPredictorTests(unittest.TestCase):
    def test_should_match_explicit_option_pattern(self):
        text = "下列正确的是 A. 选项一 B. 选项二 C. 选项三 D. 选项四"
        result = predict_choice_answer(text)
        self.assertEqual(result, "答案：A")

    def test_should_match_true_false_pattern(self):
        text = "下列说法正确还是错误？"
        result = predict_choice_answer(text)
        self.assertEqual(result, "答案：正确")

    def test_should_return_none_for_unrelated_text(self):
        text = "这是一个没有选项的普通句子"
        result = predict_choice_answer(text)
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
