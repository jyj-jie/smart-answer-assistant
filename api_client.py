"""
API客户端模块
"""
import json
import os
import re
import time
from collections import OrderedDict
import requests
from dotenv import load_dotenv
from logger_setup import get_logger
from ocr_processor import OCRProcessor

logger = get_logger(__name__)

class QAClient:
    """联网问答客户端"""
    DEFAULT_CHOICE_PROFILE = "stable"
    DEFAULT_BASE_URL = "https://api.deepseek.com/"
    DEFAULT_MODEL = "deepseek-v4-flash"
    CHOICE_PROFILE_PRESETS = {
        "stable": {
            "choice_fast_enabled": True,
            "choice_retry_enabled": True,
            "choice_first_tokens": 256,
            "choice_second_tokens": 256,
            "choice_first_timeout": 12.0,
            "choice_second_timeout": 15.0,
            "choice_total_budget": 25.0,
            "choice_fallback_enabled": True,
            "choice_fallback_tokens": 64,
            "choice_fallback_timeout": 6.0,
        },
        "fast+retry": {
            "choice_fast_enabled": True,
            "choice_retry_enabled": True,
            "choice_first_tokens": 128,
            "choice_second_tokens": 128,
            "choice_first_timeout": 8.0,
            "choice_second_timeout": 10.0,
            "choice_total_budget": 16.0,
            "choice_fallback_enabled": True,
            "choice_fallback_tokens": 48,
            "choice_fallback_timeout": 5.0,
        },
        "fast-only": {
            "choice_fast_enabled": True,
            "choice_retry_enabled": False,
            "choice_first_tokens": 96,
            "choice_second_tokens": 96,
            "choice_first_timeout": 6.0,
            "choice_second_timeout": 8.0,
            "choice_total_budget": 10.0,
            "choice_fallback_enabled": True,
            "choice_fallback_tokens": 32,
            "choice_fallback_timeout": 4.0,
        },
    }
    DEFAULT_TUNING = {
        "choice_fast_enabled": True,
        "choice_retry_enabled": True,
        "choice_first_tokens": 256,
        "choice_second_tokens": 256,
        "choice_first_timeout": 12.0,
        "choice_second_timeout": 15.0,
        "choice_total_budget": 25.0,
        "general_tokens": 512,
        "general_timeout": 20.0,
        "choice_temperature": 0.2,
        "general_temperature": 0.2,
        "choice_fallback_enabled": True,
        "choice_fallback_tokens": 64,
        "choice_fallback_timeout": 6.0,
        "choice_json_mode": True,
        "choice_prompt_example_enabled": True,
    }

    @staticmethod
    def _clean_value(value) -> str:
        """清洗配置值：去除空白、成对包裹引号和常见反引号。"""
        if value is None:
            return ""
        s = str(value).strip()
        # 多轮剥离包裹符，处理 "`https://...`"、"'xxx'"、'"xxx"' 等场景
        while len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'", "`"):
            s = s[1:-1].strip()
        return s.strip("`").strip()

    def __init__(self, config=None):
        load_dotenv(override=False)
        default_api_key = ""
        default_base_url = self.DEFAULT_BASE_URL
        default_model = self.DEFAULT_MODEL

        if config:
            self.api_key = self._clean_value(config.get("api_key", default_api_key) or os.getenv(
                "LEARN_ASSISTANT_API_KEY", default_api_key
            ))
            self.base_url = self._clean_value(config.get("base_url", default_base_url) or os.getenv(
                "LEARN_ASSISTANT_BASE_URL", default_base_url
            ))
            self.model = self._clean_value(config.get("model", default_model) or os.getenv(
                "LEARN_ASSISTANT_MODEL", default_model
            ))
        else:
            self.api_key = self._clean_value(os.getenv("LEARN_ASSISTANT_API_KEY", default_api_key))
            self.base_url = self._clean_value(os.getenv("LEARN_ASSISTANT_BASE_URL", default_base_url))
            self.model = self._clean_value(os.getenv("LEARN_ASSISTANT_MODEL", default_model))

        self.tuning = self.DEFAULT_TUNING.copy()
        if config:
            self.apply_tuning(config)
        self._normalize_temperature_for_model()

        self.session = requests.Session()
        self._answer_cache = OrderedDict()
        self._answer_cache_limit = 256

    @classmethod
    def normalize_choice_profile(cls, value) -> str:
        profile = str(value or "").strip().lower()
        if profile in cls.CHOICE_PROFILE_PRESETS:
            return profile
        return cls.DEFAULT_CHOICE_PROFILE

    def apply_choice_profile(self, profile_name: str):
        profile = self.normalize_choice_profile(profile_name)
        self.tuning.update(self.CHOICE_PROFILE_PRESETS[profile])

    @staticmethod
    def _to_bool(value, default: bool) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return default
        s = str(value).strip().lower()
        if s in ("1", "true", "yes", "on"):
            return True
        if s in ("0", "false", "no", "off"):
            return False
        return default

    @staticmethod
    def _to_int(value, default: int, min_v: int, max_v: int) -> int:
        try:
            v = int(float(str(value).strip()))
            return max(min_v, min(max_v, v))
        except Exception:
            return default

    @staticmethod
    def _to_float(value, default: float, min_v: float, max_v: float) -> float:
        try:
            v = float(str(value).strip())
            return max(min_v, min(max_v, v))
        except Exception:
            return default

    def apply_tuning(self, source: dict):
        if not isinstance(source, dict):
            return
        d = self.DEFAULT_TUNING
        profile_name = self.normalize_choice_profile(
            source.get("choice_profile", self.DEFAULT_CHOICE_PROFILE)
        )
        self.apply_choice_profile(profile_name)
        self.tuning["choice_fast_enabled"] = self._to_bool(
            source.get("choice_fast_enabled"), self.tuning["choice_fast_enabled"]
        )
        self.tuning["choice_retry_enabled"] = self._to_bool(
            source.get("choice_retry_enabled"), self.tuning["choice_retry_enabled"]
        )
        self.tuning["choice_first_tokens"] = self._to_int(
            source.get("choice_first_tokens"), d["choice_first_tokens"], 32, 512
        )
        self.tuning["choice_second_tokens"] = self._to_int(
            source.get("choice_second_tokens"), d["choice_second_tokens"], 32, 512
        )
        self.tuning["choice_first_timeout"] = self._to_float(
            source.get("choice_first_timeout"), d["choice_first_timeout"], 3.0, 30.0
        )
        self.tuning["choice_second_timeout"] = self._to_float(
            source.get("choice_second_timeout"), d["choice_second_timeout"], 3.0, 30.0
        )
        self.tuning["choice_total_budget"] = self._to_float(
            source.get("choice_total_budget"), d["choice_total_budget"], 2.0, 30.0
        )
        self.tuning["general_tokens"] = self._to_int(
            source.get("general_tokens"), d["general_tokens"], 32, 1024
        )
        self.tuning["general_timeout"] = self._to_float(
            source.get("general_timeout"), d["general_timeout"], 3.0, 60.0
        )
        self.tuning["choice_temperature"] = self._to_temperature(
            source.get("choice_temperature"), d["choice_temperature"]
        )
        self.tuning["general_temperature"] = self._to_temperature(
            source.get("general_temperature"), d["general_temperature"]
        )
        self.tuning["choice_fallback_enabled"] = self._to_bool(
            source.get("choice_fallback_enabled"), d["choice_fallback_enabled"]
        )
        self.tuning["choice_fallback_tokens"] = self._to_int(
            source.get("choice_fallback_tokens"), d["choice_fallback_tokens"], 16, 128
        )
        self.tuning["choice_fallback_timeout"] = self._to_float(
            source.get("choice_fallback_timeout"), d["choice_fallback_timeout"], 3.0, 30.0
        )
        self.tuning["choice_json_mode"] = self._to_bool(
            source.get("choice_json_mode"), d["choice_json_mode"]
        )
        self.tuning["choice_prompt_example_enabled"] = self._to_bool(
            source.get("choice_prompt_example_enabled"), d["choice_prompt_example_enabled"]
        )

    def _normalize_temperature_for_model(self):
        """按模型能力约束温度，避免无效参数导致 400。"""
        model = (self.model or "").strip().lower()
        if "kimi" in model:
            self.tuning["choice_temperature"] = 1.0
            self.tuning["general_temperature"] = 1.0
        if "deepseek" in model:
            # 对选择题保持低温提升一致性
            if self.tuning["choice_temperature"] > 0.3:
                self.tuning["choice_temperature"] = 0.2
            if self.tuning["general_temperature"] > 0.3:
                self.tuning["general_temperature"] = 0.2

    def update_config(self, api_key: str, base_url: str, model: str, tuning: dict = None):
        self.api_key = self._clean_value(api_key)
        self.base_url = self._clean_value(base_url)
        self.model = self._clean_value(model)
        if tuning:
            self.apply_tuning(tuning)
        self._normalize_temperature_for_model()

    def _build_url(self) -> str:
        base = self.base_url.strip().rstrip("/")
        if base.lower().endswith("/v1"):
            return base + "/chat/completions"
        return base + "/v1/chat/completions"

    @staticmethod
    def _to_temperature(value, default: float) -> float:
        return QAClient._to_float(value, default, 0.0, 2.0)

    @staticmethod
    def _looks_like_option_list(text: str) -> bool:
        """判断文本是否像题目选项列表，避免误把首个 A 当答案。"""
        s = (text or "").strip()
        if not s:
            return False
        return bool(
            re.search(r"(?:^|\s)A[\.\、\)]\s*[\s\S]*?(?:^|\s)B[\.\、\)]\s*[\s\S]*?(?:^|\s)C[\.\、\)]", s, flags=re.IGNORECASE)
            or re.search(r"(?:^|\s)Ａ[\.\、\)]\s*[\s\S]*?(?:^|\s)Ｂ[\.\、\)]\s*[\s\S]*?(?:^|\s)Ｃ[\.\、\)]", s)
        )

    @staticmethod
    def _extract_json_answer(text: str) -> str:
        """尝试从 JSON/伪JSON 文本提取 answer 字段。"""
        s = (text or "").strip()
        if not s:
            return ""
        patterns = [
            r'["\']answer["\']\s*:\s*["\']?([A-DＡ-Ｄ])["\']?',
            r'["\']ans["\']\s*:\s*["\']?([A-DＡ-Ｄ])["\']?',
        ]
        for p in patterns:
            m = re.search(p, s, flags=re.IGNORECASE)
            if m:
                return m.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
        return ""

    @staticmethod
    def _extract_from_content_strict(text: str) -> str:
        """从 content 严格提取选项字母，支持多种置信度模式。"""
        s = (text or "").strip()
        if not s:
            return ""

        # 0. JSON 模式（最高优先级）
        m_json = QAClient._extract_json_answer(s)
        if m_json:
            return m_json

        # 1. 最高置信度：被双方括号包裹的字母（[[A]]）
        m = re.search(r"\[\[([A-DＡ-Ｄ])\]\]", s, flags=re.IGNORECASE)
        if m:
            return m.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")

        # 2. 高置信度：带结论引导词的单字母
        conclusion_patterns = [
            r"(?:正确答案|最终答案|答案|结论|应选|选择|故选|选)\s*(?:是|为|:|：)?\s*([A-DＡ-Ｄ])(?:\s|$|\.|\、)",
            r"(?:答案|选项|项)\s*(?:是|为|:|：)?\s*([A-DＡ-Ｄ])\b",
        ]
        for p in conclusion_patterns:
            m = re.search(p, s, flags=re.IGNORECASE)
            if m:
                return m.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")

        # 3. 处理单字母全匹配
        if re.fullmatch(r"[A-DＡ-Ｄ]", s, flags=re.IGNORECASE):
            return s.upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")

        return ""

    @staticmethod
    def _extract_from_reasoning_strict(text: str) -> str:
        """从 reasoning 文本中做严格答案提取，必须包含明确结论。"""
        # reasoning 中只接受极其明确的模式，避免误抓推理过程中的字母
        s = (text or "").strip()
        if not s:
            return ""

        # 0. JSON 模式（最高优先级）
        m_json = QAClient._extract_json_answer(s)
        if m_json:
            return m_json

        # 1. 优先找结论界定符
        m = re.search(r"\[\[([A-DＡ-Ｄ])\]\]", s, flags=re.IGNORECASE)
        if m:
            return m.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")

        # 2. 找结尾处的明确结论
        # 只看最后 100 个字符
        tail_text = s[-100:]
        patterns = [
            r"(?:最终答案|结论是|故选|应选|答案为)\s*(?:是|为|:|：)?\s*([A-DＡ-Ｄ])\b",
            r"([A-DＡ-Ｄ])\s*[\.\、\)\-:：]\s*[^A-DＡ-Ｄ\n]{0,10}正确",
        ]
        for p in patterns:
            m = re.search(p, tail_text, flags=re.IGNORECASE)
            if m:
                return m.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
        
        return ""

    @staticmethod
    def _extract_final_conclusion(text: str) -> str:
        """流结束后的最后一次深度提取，专为解决推理型大模型的‘think’问题设计。"""
        s = (text or "").strip()
        if not s:
            return ""

        m_json = QAClient._extract_json_answer(s)
        if m_json:
            return m_json
        
        # 1. 寻找明确的界定符 [[X]]
        m = re.search(r"\[\[([A-DＡ-Ｄ])\]\]", s, flags=re.IGNORECASE)
        if m:
            return m.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
            
        # 2. 寻找结论引导词
        conclusion_patterns = [
            r"(?:最终答案|结论是|故选|应选|答案为|选择)\s*(?:是|为|:|：)?\s*([A-DＡ-Ｄ])(?:\s|$|\.|\、)",
            r"([A-DＡ-Ｄ])\s*[\.\、\)\-:：]\s*[^A-DＡ-Ｄ\n]{0,20}(?:正确|是答案)",
        ]
        for p in conclusion_patterns:
            m = re.search(p, s, flags=re.IGNORECASE)
            if m:
                return m.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")

        # 3. 如果包含推理过程，我们寻找最后一个单独出现的 A/B/C/D
        # 排除掉选项列表
        clean_text = s
        if QAClient._looks_like_option_list(s):
            # 找到最后一个选项标识（如 D. xxx）之后的内容
            parts = re.split(r"(?:^|\s)[DＤ][\.\、\)]\s*", s, maxsplit=1)
            if len(parts) > 1:
                clean_text = parts[1]
        
        # 在清洗后的文本中找最后一个单字母
        letters = re.findall(r"\b([A-DＡ-Ｄ])\b", clean_text, flags=re.IGNORECASE)
        if letters:
            return letters[-1].upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
        
        # 4. 如果还是没找到，尝试在整个文本中找最后一个单字母（哪怕它没空格边界）
        # 但要避开像 "AI"、"2D" 这样的词
        all_letters = re.findall(r"(?<![a-zA-Z])[A-DＡ-Ｄ](?![a-zA-Z])", s)
        if all_letters:
            return all_letters[-1].upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
        
        return ""

    @staticmethod
    def _extract_answer_from_data(data: dict):
        """从响应中提取答案，兼容 content 与 reasoning_content。"""
        message = data.get("choices", [{}])[0].get("message", {})
        content = (message.get("content") or "").strip()
        reasoning_content = (message.get("reasoning_content") or "").strip()
        finish_reason = data.get("choices", [{}])[0].get("finish_reason")

        logger.info(f"AI原始返回内容: '{content}'")
        # 非流式优先走严格提取，避免把选项列表误判为答案。
        result = QAClient._extract_from_content_strict(content)
        if not result and reasoning_content:
            result = QAClient._extract_from_reasoning_strict(reasoning_content)
        if not result and content and not QAClient._looks_like_option_list(content):
            result = QAClient._extract_final_conclusion(content)
        if (
            not result
            and reasoning_content
            and not QAClient._looks_like_option_list(reasoning_content)
        ):
            result = QAClient._extract_final_conclusion(reasoning_content)

        return result, content, reasoning_content, finish_reason

    def _stream_request_and_extract(self, headers: dict, payload: dict, timeout: float):
        """核心API请求方法，支持流式解析并早停以极致提速。"""
        url = self._build_url()
        payload["stream"] = True
        
        start_ts = time.monotonic()
        full_content = ""
        full_reasoning = ""
        finish_reason = None
        
        try:
            # timeout 这里设置的是连接超时和读取初始字节超时
            response = self.session.post(url, headers=headers, json=payload, timeout=(5.0, timeout), stream=True)
            response.raise_for_status()
            if not hasattr(response, "iter_lines"):
                # 兼容非流式响应（如单测桩对象或网关降级返回）
                data = response.json() if hasattr(response, "json") else {}
                close_fn = getattr(response, "close", None)
                if callable(close_fn):
                    close_fn()
                return self._extract_answer_from_data(data)
            
            for line in response.iter_lines():
                # 1. 检查总耗时是否超过 budget
                elapsed = time.monotonic() - start_ts
                if elapsed > timeout:
                    logger.warning(f"流式读取总耗时超时 ({elapsed:.2f}s > {timeout}s)")
                    break

                if not line:
                    continue
                
                line_text = line.decode("utf-8").strip()
                if not line_text.startswith("data: "):
                    continue
                
                if line_text == "data: [DONE]":
                    break
                
                try:
                    # 去掉 'data: ' 前缀
                    data_str = line_text[6:].strip()
                    if not data_str:
                        continue
                    
                    data = json.loads(data_str)
                    choices = data.get("choices", [])
                    if not choices:
                        continue
                    
                    delta = choices[0].get("delta", {})
                    
                    # 1. 处理推理流
                    rc = delta.get("reasoning_content", "")
                    if rc:
                        full_reasoning += rc
                        # 在推理流中尝试实时提取（仅限高置信度模式）
                        ans = self._extract_from_reasoning_strict(full_reasoning)
                        if ans:
                            logger.info(f"流式早停(从推理流提取): {ans}, 耗时: {time.monotonic() - start_ts:.2f}s")
                            response.close()
                            return ans, full_content, full_reasoning, "early_stop"
                    
                    # 2. 处理内容流
                    c = delta.get("content", "")
                    if c:
                        full_content += c
                        # 在内容流中尝试实时提取
                        ans = self._extract_from_content_strict(full_content)
                        if ans:
                            logger.info(f"流式早停(从内容流提取): {ans}, 耗时: {time.monotonic() - start_ts:.2f}s")
                            response.close()
                            return ans, full_content, full_reasoning, "early_stop"
                    
                    if choices[0].get("finish_reason"):
                        finish_reason = choices[0].get("finish_reason")
                        
                except json.JSONDecodeError:
                    # 忽略不完整的 JSON 行
                    continue
                except Exception as e:
                    logger.error(f"解析流式数据行出错: {e}, 行内容: {line_text[:100]}")
                    continue
            
            # 循环结束（不论是因为 DONE 还是超时）
            response.close()
            
            # 最后尝试从完整累积的文本中提取
            final_ans = self._extract_final_conclusion(full_content)
            if not final_ans and full_reasoning:
                final_ans = self._extract_final_conclusion(full_reasoning)
            
            if final_ans:
                logger.info(f"流结束提取到答案: {final_ans}")
            
            return final_ans, full_content, full_reasoning, finish_reason

        except requests.exceptions.Timeout:
            logger.warning(f"API请求超时 ({timeout}s)")
            raise
        except Exception as e:
            logger.error(f"流式请求异常: {str(e)}")
            raise

    @staticmethod
    def _normalize_choice_question_text(question: str) -> str:
        """规范化选项排版，帮助模型稳定识别 A/B/C/D 选项结构，并尝试修复常见OCR错误。"""
        s = (question or "").strip()
        if not s:
            return s
            
        # --- 新增：OCR 常见乱码启发式修复 ---
        # 修复选项A被识别成"有"、"月"、"日"等的情况。如果文本中包含 B C D 但没有 A
        if not re.search(r"(?:^|\s)[AＡ][\.\、\)]?\s+", s) and re.search(r"(?:^|\s)[BＢ][\.\、\)]?\s+", s):
            s = re.sub(r"(?:^|\s)(?:有|月|日|口)\s*([0-9A-Za-z\u4e00-\u9fa5])", r" A \1", s, count=1)
            
        # 将 "A xxx B yyy C zzz D www" 规范化为多行 "A. xxx"
        normalized = re.sub(
            r"(?<![A-Za-z])([A-DＡ-Ｄ])\s+(?=[^\s])",
            r"\n\1. ",
            s,
            flags=re.IGNORECASE,
        ).strip()
        return normalized.lstrip("\n").strip()

    def answer(self, question: str) -> str:
        if not self.api_key or not self.base_url or not self.model:
            return (
                "未配置联网模型参数。\n"
                "请在 .env 中填写 LEARN_ASSISTANT_API_KEY / LEARN_ASSISTANT_BASE_URL / "
                "LEARN_ASSISTANT_MODEL 后重试。"
            )

        prompt = "你是一个答题助手。请直接给出答案，不要输出无关内容。"
        fast_prompt = (
            "你是选择题答题助手。下面是OCR识别的题目原文，可能包含错字或乱码。\n"
            "任务：分析题目并给出正确答案。\n"
            "要求：最终结论必须以 [[X]] 格式输出（例如 [[A]] 或 [[B]]），不要输出无关内容。"
        )
        fast_prompt_json = (
            "你是选择题答题助手。下面是OCR识别的题目原文，可能包含错字或乱码。\n"
            "任务：分析题目并给出最可能的选项。\n"
            "硬性要求：仅输出一个 JSON 对象，且只能包含 answer 字段，例如 {\"answer\":\"A\"}。\n"
            "不要解释，不要 markdown，不要代码块，不要额外字段。"
        )
        if self.tuning["choice_prompt_example_enabled"]:
            fast_prompt_json += "\n示例：题目: 1+1=? A.1 B.2 C.3 D.4 -> {\"answer\":\"B\"}"
        force_prompt = "你必须且只能输出 JSON：{\"answer\":\"A\"}（answer 只能是 A/B/C/D），不要解释。"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = self._build_url()

        try:
            is_choice = OCRProcessor.is_choice_question(question)
            # 选择题场景：优先直发OCR原文，减少额外处理导致的信息损失
            normalized_question = (question or "").strip()
            if not normalized_question:
                return ""
            # 防止OCR把整屏噪声都送进模型导致慢和不稳定
            normalized_question = normalized_question[:1200]
            cache_key = OCRProcessor.normalize_text(normalized_question)
            if cache_key:
                cached = self._answer_cache.get(cache_key)
                if cached:
                    self._answer_cache.move_to_end(cache_key)
                    return cached
            if is_choice:
                choice_prompt = fast_prompt_json if self.tuning["choice_json_mode"] else fast_prompt
                if self.tuning["choice_fast_enabled"]:
                    plan = [(
                        choice_prompt,
                        self.tuning["choice_first_tokens"],
                        self.tuning["choice_first_timeout"],
                        self.tuning["choice_temperature"],
                    )]
                else:
                    plan = [(
                        choice_prompt,
                        self.tuning["general_tokens"],
                        self.tuning["general_timeout"],
                        self.tuning["general_temperature"],
                    )]
            else:
                plan = [(
                    prompt,
                    self.tuning["general_tokens"],
                    self.tuning["general_timeout"],
                    self.tuning["general_temperature"],
                )]

            if is_choice and self.tuning["choice_retry_enabled"]:
                # 二次补偿仍保持“只输出字母”，避免冗长输出影响速度
                plan.append((
                    choice_prompt,
                    self.tuning["choice_second_tokens"],
                    self.tuning["choice_second_timeout"],
                    self.tuning["choice_temperature"],
                ))

            last_content = ""
            deadline = (time.monotonic() + self.tuning["choice_total_budget"]) if is_choice else None
            for idx, (use_prompt, max_tokens, timeout_sec, temperature) in enumerate(plan):
                effective_timeout = timeout_sec
                if deadline is not None:
                    remain = deadline - time.monotonic()
                    if remain <= 0.15:
                        logger.warning("达到选择题总时延预算，停止后续补偿请求。")
                        break
                    effective_timeout = max(0.15, min(timeout_sec, remain))
                payload = {
                    "model": self.model,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "messages": [
                        {"role": "system", "content": use_prompt},
                        {"role": "user", "content": normalized_question},
                    ],
                }
                logger.debug(f"API请求 Payload: {json.dumps(payload, ensure_ascii=False)}")
                # 极致提速：引入流式解析与早停
                result, content, reasoning_content, finish_reason = self._stream_request_and_extract(headers, payload, effective_timeout)
                last_content = content

                if not result and idx == len(plan) - 1 and is_choice:
                    # 如果所有流式尝试都失败，且是最后一次计划，尝试一次非流式请求
                    logger.warning("所有流式尝试均未获取答案，尝试一次非流式请求...")
                    try:
                        payload["stream"] = False
                        resp = self.session.post(url, headers=headers, json=payload, timeout=effective_timeout)
                        resp.raise_for_status()
                        data = resp.json()
                        result, content, reasoning_content, finish_reason = self._extract_answer_from_data(data)
                        last_content = content
                    except Exception as e:
                        logger.error(f"非流式补偿请求失败: {e}")

                if result:
                    logger.info(f"API成功获取答案: {result}")
                    if cache_key:
                        self._answer_cache[cache_key] = result
                        self._answer_cache.move_to_end(cache_key)
                        while len(self._answer_cache) > self._answer_cache_limit:
                            self._answer_cache.popitem(last=False)
                    return result

                if idx < len(plan) - 1:
                    logger.warning(
                        f"第{idx + 1}次请求未提取到答案，进行补偿请求。"
                        f"finish_reason={finish_reason}, content_len={len(content)}, reasoning_len={len(reasoning_content)}"
                    )

            if is_choice and self.tuning["choice_fallback_enabled"]:
                if deadline is not None and (deadline - time.monotonic()) <= 0.15:
                    logger.warning("预算耗尽，跳过兜底请求。")
                    return ""
                logger.warning("进入选择题兜底请求，强制返回 A/B/C/D 之一。")
                fallback_payload = {
                    "model": self.model,
                    "temperature": self.tuning["choice_temperature"],
                    "max_tokens": self.tuning["choice_fallback_tokens"],
                    "messages": [
                        {"role": "system", "content": force_prompt},
                        {"role": "user", "content": normalized_question},
                    ],
                }
                fallback_timeout = self.tuning["choice_fallback_timeout"]
                if deadline is not None:
                    fallback_timeout = max(0.15, min(fallback_timeout, deadline - time.monotonic()))
                
                # 极致提速：兜底请求也启用流式早停
                result, content, reasoning_content, _finish_reason = self._stream_request_and_extract(headers, fallback_payload, fallback_timeout)
                if result:
                    logger.info(f"兜底请求获取答案: {result}")
                    if cache_key:
                        self._answer_cache[cache_key] = result
                        self._answer_cache.move_to_end(cache_key)
                        while len(self._answer_cache) > self._answer_cache_limit:
                            self._answer_cache.popitem(last=False)
                    return result
                merged = f"{content}\n{reasoning_content}".strip()
                # 稳定优先：最后一步宽松抓取末尾字母，尽量避免空返回
                tail = re.search(r"([A-DＡ-Ｄ])\s*$", merged, flags=re.IGNORECASE)
                if tail:
                    c = tail.group(1).upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
                    logger.warning(f"兜底宽松抓取末尾字母: {c}")
                    return c
                letters = re.findall(r"\b([A-DＡ-Ｄ])\b", merged, flags=re.IGNORECASE)
                if letters:
                    c = letters[-1].upper().replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
                    logger.warning(f"兜底宽松抓取最后字母: {c}")
                    return c
                logger.warning("兜底请求仍未提取到严格答案，返回空结果。")

            logger.warning(f"无法从AI响应中提取标准答案格式。原始内容: '{last_content}'")
            if last_content and len(last_content) < 10:
                return f"答案：{last_content}"
            return ""

        except requests.exceptions.Timeout:
            raise Exception("请求超时，请检查网络连接")
        except requests.exceptions.ConnectionError:
            raise Exception("网络连接失败，请检查网络")
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else None
            if status == 401:
                raise Exception("API密钥无效或已过期")
            if status == 429:
                raise Exception("API请求频率过高，请稍后重试")
            
            detail = ""
            if e.response is not None:
                try:
                    err_json = e.response.json()
                    detail = f"，详情：{json.dumps(err_json, ensure_ascii=False)}"
                except Exception:
                    detail = f"，详情：{(e.response.text or '')[:200]}"
            raise Exception(f"HTTP错误：{status}{detail}")
        except Exception as e:
            raise Exception(f"请求失败：{str(e)}")
