"""
选择题预测模块
"""
import re
from typing import Optional


def predict_choice_answer(text: str) -> Optional[str]:
    """为选择题提供启发式预测答案。"""
    text_lower = text.lower()

    # 判断题快速处理
    if "正确" in text_lower and "错误" in text_lower:
        if "正确还是错误" in text_lower or "对还是错" in text_lower:
            return "答案：正确"
        if "正确的是" in text_lower or "下列正确" in text_lower:
            return "答案：正确"
        if "错误的是" in text_lower or "下列错误" in text_lower:
            return "答案：错误"
        if "不正确" in text_lower or "错误的是" in text_lower:
            return "答案：错误"

    # 单选题模式识别
    patterns = [
        # 肯定模式
        (r".*正确.*?([ABCD])[\.、].*", r"答案：\1"),
        (r".*答案.*?([ABCD])[\.、].*", r"答案：\1"),
        (r".*选择.*?([ABCD])[\.、].*", r"答案：\1"),
        # 否定模式
        (r".*错误.*?([ABCD])[\.、].*", r"答案：\1"),
        (r".*不正确.*?([ABCD])[\.、].*", r"答案：\1"),
        (r".*不是.*?([ABCD])[\.、].*", r"答案：\1"),
    ]

    for pattern, replacement in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return replacement.replace(r"\1", match.group(1).upper())

    # 关键词启发式判断：增加权重系统
    positive_keywords = ["正确", "对", "是", "能够", "可以", "应该", "必须", "真", "符合"]
    negative_keywords = ["错误", "不对", "不是", "不能", "不可以", "不应该", "不必", "假", "不符合"]
    
    # 额外增加“选项出现频率”和“语义肯定词位置”权重
    options = {}
    for option in ["A", "B", "C", "D"]:
        # 兼容更多分隔符，如 A) A. A、 A:
        option_pattern = rf"{option}[\.、\)\: ]\s*(.+?)(?=[A-D][\.、\)\: ]|$)"
        matches = re.findall(option_pattern, text, re.IGNORECASE | re.DOTALL)
        if matches:
            option_text = matches[0].strip()
            # 基础关键词得分
            score = sum(2 for kw in positive_keywords if kw in option_text)
            score -= sum(2 for kw in negative_keywords if kw in option_text)
            
            # 特殊加成：如果选项中包含“以上都对”或“全部”
            if any(kw in option_text for kw in ["以上都对", "以上皆是", "以上全部"]):
                score += 5
            # 特殊扣分：如果包含“以上都不对”
            if any(kw in option_text for kw in ["以上都不对", "以上均错"]):
                score -= 3
                
            options[option] = score

    if options:
        # 优先选得分最高的，若得分一致则选第一个（通常A）
        best_option = max(options, key=lambda k: (options[k], -ord(k)))
        if options[best_option] > 0:
            return f"答案：{best_option}"
        # 暴力兜底：如果有选项但没得分，按字母序选第一个（A或第一个出现的）
        first_option = sorted(options.keys())[0]
        return f"答案：{first_option}"

    # 最后的最后：尝试解析“正确”、“错误”文字（判断题）
    if "正确" in text or "对" in text or "√" in text:
        return "答案：正确"
    if "错误" in text or "错" in text or "×" in text:
        return "答案：错误"

    # 最后的最后：如果正则没切出选项文本，直接搜字母
    all_letters = re.findall(r"[A-D]", text.upper())
    if all_letters:
        return f"答案：{all_letters[0]}"

    return None
