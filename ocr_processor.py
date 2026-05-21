"""
OCR处理模块
"""
import re
from typing import Tuple
import pytesseract


class OCRProcessor:
    """OCR处理器"""
    
    @staticmethod
    def normalize_text(text: str) -> str:
        """标准化文本"""
        return " ".join(text.split()).strip()
    
    @staticmethod
    def is_choice_question(text: str) -> bool:
        """判断是否为选择题"""
        patterns = [
            r"(?:^|\s)[A-DＡ-Ｄ][\.\、\s]",
            r"(?:^|\s)[①②③④][\.\、\s]?",
            r"正确的是|错误的是|不正确的是|下列.*?是|下列.*?不",
        ]
        return any(re.search(p, text, flags=re.IGNORECASE) for p in patterns)
    
    @staticmethod
    def compact_choice_text(text: str, max_len: int = 380) -> str:
        """压缩选择题文本，保留关键信息"""
        s = OCRProcessor.normalize_text(text)
        if len(s) <= max_len:
            return s
        # 优先截取题干 + 选项起始段
        option_pos = None
        for token in ["A.", "A、", "A ", "Ａ.", "①", "选项A"]:
            pos = s.find(token)
            if pos != -1:
                option_pos = pos
                break
        if option_pos and option_pos > 30:
            return s[: option_pos + 260][:max_len]
        return s[:max_len]
    
    @staticmethod
    def ocr_auto(img, lang: str) -> str:
        """自动OCR模式"""
        quick = OCRProcessor.ocr_fast(img, lang)
        if len(quick.strip()) < 10:
            return quick
        accurate = OCRProcessor.ocr_accurate(img, lang)
        return accurate if len(accurate) >= len(quick) else quick
    
    @staticmethod
    def ocr_fast(img, lang: str) -> str:
        """快速OCR"""
        fast_img = img.convert("L")
        return pytesseract.image_to_string(fast_img, lang=lang, config="--oem 1 --psm 7")
    
    @staticmethod
    def ocr_accurate(img, lang: str) -> str:
        """精确OCR"""
        accurate_img = img.convert("L")
        return pytesseract.image_to_string(accurate_img, lang=lang, config="--oem 1 --psm 6")
    
    @staticmethod
    def extract_choice_answer(content: str) -> str:
        """从AI回复中提取选择题答案"""
        if not content:
            return ""
            
        # 0. 预处理：剥离可能存在的旧标签（防止套娃）
        content = content.strip()
        for p in ["[缓存]", "[预测]", "[题库]", "答案：", "答案:"]:
            if content.startswith(p):
                content = content[len(p):].strip()
        
        if not content:
            return ""
        
        # 1. 优先尝试直接提取 A/B/C/D 字母
        # 匹配 "A"、"B."、"C、" 或者单独的 "D"
        patterns = [
            r"^([A-DＡ-Ｄ])$",                       # 只有字母
            r"^([A-DＡ-Ｄ])[\.、\)\: ]",             # 字母开头带标点
            r"答案[是：:]?\s*([A-DＡ-Ｄ])",          # 答案：A, 答案是A
            r"选项[是：:]?\s*([A-DＡ-Ｄ])",          # 选项：A, 选项是A
            r"选择[：:]?\s*([A-DＡ-Ｄ])",            # 选择 B
            r"正确[选项答案是：:]*\s*([A-DＡ-Ｄ])",   # 正确答案是A
            r"(?:^|\s)([A-DＡ-Ｄ])(?:\.|\、|\s|$)", # 句子中的字母
        ]
        
        for pattern in patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                answer = match.group(1)
                # 统一转换为半角大写
                return answer.upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
        
        # 2. 处理特殊数字编号选项 ①②③④ -> ABCD
        circle_map = {"①": "A", "②": "B", "③": "C", "④": "D"}
        for circle, letter in circle_map.items():
            if circle in content:
                return letter

        # 3. 处理判断题
        if any(word in content for word in ["正确", "对", "√", "✓", "是"]):
            return "答案：正确"
        if any(word in content for word in ["错误", "错", "×", "✗", "否"]):
            return "答案：错误"
        
        # 4. 如果内容很短且没匹配到模式，很可能是填空或简答，直接返回
        if len(content) < 15:
            return f"答案：{content}"
            
        # 5. 实在匹配不到，返回空让上层触发重试或回退
        return ""
