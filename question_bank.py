"""
题库管理模块
"""
import csv
import json
import os
import re
import threading
from collections import OrderedDict
from difflib import SequenceMatcher
from ocr_processor import OCRProcessor


class QuestionBank:
    """题库管理器，支持延迟加载"""
    _MISS = object()

    def __init__(self):
        self.questions = {}
        self._all_items = []
        self._question_items = []
        self._keyword_index = []
        self._title_index = []
        self._lookup_cache = OrderedDict()
        self._lookup_cache_limit = 800
        self.file_path = None
        self.loaded = False
        self.lock = threading.Lock()
    
    def load_from_file(self, file_path):
        """延迟加载题库文件"""
        with self.lock:
            if self.loaded and self.file_path == file_path:
                return
            
            self.file_path = file_path
            self.questions = {}
            self._all_items = []
            self._question_items = []
            self._keyword_index = []
            self._title_index = []
            self._lookup_cache.clear()
            
            try:
                if file_path.endswith('.json'):
                    self._load_json(file_path)
                elif file_path.endswith('.csv'):
                    self._load_csv(file_path)
                elif file_path.endswith('.md'):
                    self._load_md(file_path)
                else:
                    self._load_txt(file_path)
                self._build_keyword_index()
                self._question_items = list(self.questions.items())
                self.loaded = True
            except Exception as e:
                raise Exception(f"题库加载失败：{str(e)}")
    
    @staticmethod
    def _extract_keywords(text: str):
        """提取中文词干关键词，用于快速匹配"""
        s = (text or "").strip()
        s = re.sub(r'[A-Dａ-ｄA-D][\.\、\)\）]\s*', ' ', s, flags=re.IGNORECASE)
        s = re.sub(r'[^\u4e00-\u9fa5a-zA-Z0-9]', ' ', s)
        words = set()
        chinese = re.findall(r'[\u4e00-\u9fa5]+', s)
        for w in chinese:
            words.add(w)
            for i in range(len(w)-1):
                words.add(w[i:i+2])
        english = re.findall(r'[a-zA-Z]{2,}', s)
        words.update(w.lower() for w in english)
        return words

    def _add_question(self, question: str, answer: str):
        """添加题目：dict保留首次（精确匹配用），list保留全部（计数+索引）"""
        if not question or not answer:
            return
        if question not in self.questions:
            self.questions[question] = answer
        self._all_items.append((question, answer))

    def _build_keyword_index(self):
        """预构建双重关键词索引：全文索引 + 题干索引"""
        self._keyword_index = []
        self._title_index = []
        for question, answer in self._all_items:
            kw = self._extract_keywords(question)
            self._keyword_index.append((kw, question, answer))
            title = self._extract_title_only(question)
            title_kw = self._extract_keywords(title)
            self._title_index.append((title_kw, title, question, answer))

    @staticmethod
    def _extract_title_only(question: str) -> str:
        """从完整题目中提取题干部分（去掉选项）"""
        s = (question or "").strip()
        m = re.search(r'\s?[A-DＡ-Ｄ][\.\、\)\：]\s*', s, re.IGNORECASE)
        if m:
            return s[:m.start()].strip()
        return s

    @staticmethod
    def _ocr_normalize(text: str) -> str:
        """对OCR常见乱码进行启发式修复"""
        if not text:
            return ""
        confusion_map = {
            '曰': '日', '巳': '已', '己': '已',
            '未': '末', '土': '士', '干': '千',
            '王': '主', '人': '入', '大': '太',
            '准': '淮', '子': '了', '午': '牛',
            '问': '间', '白': '自', '刁': '习',
        }
        result = []
        for ch in text:
            result.append(confusion_map.get(ch, ch))
        return "".join(result)

    def _load_json(self, file_path):
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for item in data:
                if isinstance(item, dict) and 'question' in item and 'answer' in item:
                    self._add_question(
                        OCRProcessor.normalize_text(item['question']),
                        item['answer']
                    )
    
    def _load_csv(self, file_path):
        with open(file_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2:
                    self._add_question(
                        OCRProcessor.normalize_text(row[0]),
                        row[1]
                    )

    def _load_md(self, file_path):
        """解析 .md 题库：以 **N. / ## N. 为边界分割，兼容多种标题/选项/答案格式"""
        with open(file_path, 'r', encoding='utf-8') as f:
            text = f.read()
        raw_blocks = re.split(r'\n(?=(?:\*\*\d+[\.\、]|##\s*\d+[\.\、]))', text)
        for raw in raw_blocks:
            block = raw.strip()
            if not block:
                continue
            title = ""
            title_m = re.search(r'\*\*\d+[\.\、]\s*(.+?)\*\*', block)
            if title_m:
                title = title_m.group(1).strip()
            else:
                title_m2 = re.search(r'^##\s*\d+[\.\、]\s*(.+?)$', block, flags=re.MULTILINE)
                if title_m2:
                    title = title_m2.group(1).strip()
            if not title:
                continue
            options = []
            for m in re.finditer(r'^\s*(?:-\s*)?([A-DＡ-Ｄ])[\.\、\）\)]\s*(.+?)$', block, flags=re.MULTILINE):
                opt_letter = m.group(1).upper().translate(str.maketrans("ＡＢＣＤ", "ABCD"))
                opt_text = m.group(2).strip()
                options.append(f"{opt_letter}. {opt_text}")
            options = options[:4]
            ans_m = re.search(r'(?:>|##\s*|\*\*)\s*正确答案\s*[:：]\s*\*?\*?\s*([A-DＡ-Ｄ])', block)
            if not ans_m:
                continue
            ans_letter = ans_m.group(1).upper().translate(str.maketrans("ＡＢＣＤ", "ABCD"))
            full_q = title + " " + " ".join(options) if options else title
            self._add_question(
                OCRProcessor.normalize_text(full_q),
                f"答案：{ans_letter}"
            )
    
    def _load_txt(self, file_path):
        with open(file_path, 'r', encoding='utf-8') as f:
            raw_lines = [line.strip() for line in f.readlines() if line.strip()]
        if not raw_lines:
            return

        three_count = self._load_txt_3line(raw_lines)
        if three_count > 0:
            return

        pair_count = self._load_txt_pairs(raw_lines)
        if pair_count > 0:
            return

        qa_count = self._load_txt_with_answer_key(file_path, raw_lines)
        if qa_count > 0:
            return

        content = "\n".join(raw_lines)
        blocks = content.split('\n\n')
        for block in blocks:
            lines = [line.strip() for line in block.split('\n') if line.strip()]
            if len(lines) >= 2:
                self._add_question(
                    OCRProcessor.normalize_text(lines[0]),
                    lines[1]
                )

    @staticmethod
    def _is_option_line(line: str) -> bool:
        """检测是否为选择题选项行（至少包含A/B/C/D中3个选项标签）"""
        s = (line or "").strip()
        count = 0
        for letter in ['A', 'B', 'C', 'D']:
            if re.search(rf'(?:^|\s){letter}[\.\、\)\：\s]', s, re.IGNORECASE):
                count += 1
        return count >= 3

    @staticmethod
    def _is_answer_line(line: str) -> bool:
        s = (line or "").strip()
        return bool(
            re.match(r"^(?:答案|answer)\s*[:：]\s*.+$", s, flags=re.IGNORECASE)
            or re.match(r"^\d+\s*[\.\、\s:：-]*\s*[A-DＡ-Ｄ]\s*$", s, flags=re.IGNORECASE)
        )

    @staticmethod
    def _normalize_answer_text(line: str) -> str:
        s = (line or "").strip()
        if re.match(r"^\d+\s*[\.\、\s:：-]*\s*[A-DＡ-Ｄ]\s*$", s, flags=re.IGNORECASE):
            m = re.search(r"([A-DＡ-Ｄ])", s, flags=re.IGNORECASE)
            if m:
                letter = m.group(1).upper().translate(str.maketrans("ＡＢＣＤ", "ABCD"))
                return f"答案：{letter}"
        return s

    @staticmethod
    def _strip_question_number(line: str) -> str:
        return re.sub(r"^\s*\d+\s*[\.\、\s:：-]*", "", (line or "").strip())

    def _load_txt_3line(self, lines):
        """处理3行一组格式：题号+题干 / 选项行 / 答案行
        示例：
          1、2016年，AI程序AlphaGo战胜了围棋冠军李世石...
          A 谷歌DeepMind B 微软研究院 C 苹果实验室 D 亚马逊AWS
          答案：A
        """
        loaded = 0
        i = 0
        while i < len(lines) - 2:
            q_line = lines[i]
            opt_line = lines[i + 1]
            ans_line = lines[i + 2]

            if not re.match(r'^\s*\d+\s*[\.\、]', q_line):
                i += 1
                continue
            if not self._is_option_line(opt_line):
                i += 1
                continue
            if not self._is_answer_line(ans_line):
                i += 1
                continue

            title = self._strip_question_number(q_line)
            full_q = title + " " + OCRProcessor.normalize_text(opt_line)
            question = OCRProcessor.normalize_text(full_q)
            answer = self._normalize_answer_text(ans_line)
            if question and answer:
                self._add_question(question, answer)
                loaded += 1
            i += 3
        return loaded

    def _load_txt_pairs(self, lines):
        loaded = 0
        i = 0
        while i < len(lines) - 1:
            q_line = lines[i]
            a_line = lines[i + 1]
            if self._is_answer_line(a_line):
                question = OCRProcessor.normalize_text(self._strip_question_number(q_line))
                answer = self._normalize_answer_text(a_line)
                if question and answer:
                    self._add_question(question, answer)
                    loaded += 1
                i += 2
                continue
            i += 1
        return loaded

    def _load_txt_with_answer_key(self, file_path: str, question_lines):
        answer_map = self._load_nearby_answer_key(file_path)
        if not answer_map:
            return 0

        loaded = 0
        for line in question_lines:
            m = re.match(r"^\s*(\d+)\s*[\.\、\s:：-]*(.+)$", line)
            if not m:
                continue
            idx = int(m.group(1))
            q_text = m.group(2).strip()
            question = OCRProcessor.normalize_text(q_text)
            answer = answer_map.get(idx)
            if question and answer:
                self._add_question(question, answer)
                loaded += 1
        return loaded

    def _load_nearby_answer_key(self, file_path: str):
        base_dir = os.path.dirname(file_path)
        base_name = os.path.basename(file_path)
        stem, ext = os.path.splitext(base_name)
        candidates = [
            os.path.join(base_dir, f"{stem}答案{ext}"),
            os.path.join(base_dir, f"{stem}_答案{ext}"),
            os.path.join(base_dir, f"{stem}-答案{ext}"),
            os.path.join(base_dir, "测试题库答案.txt"),
        ]
        if "题库" in stem:
            candidates.append(os.path.join(base_dir, f"{stem.replace('题库', '题库答案')}{ext}"))
        if "题目" in stem:
            candidates.append(os.path.join(base_dir, f"{stem.replace('题目', '答案')}{ext}"))

        for p in candidates:
            if not p or not os.path.exists(p):
                continue
            answer_map = {}
            with open(p, 'r', encoding='utf-8', errors='ignore') as f:
                for raw in f:
                    line = raw.strip()
                    m = re.match(r"^\s*(\d+)\s*[\.\、\s:：-]*\s*([A-DＡ-Ｄ])\s*$", line, flags=re.IGNORECASE)
                    if not m:
                        continue
                    idx = int(m.group(1))
                    letter = m.group(2).upper().translate(str.maketrans("ＡＢＣＤ", "ABCD"))
                    answer_map[idx] = f"答案：{letter}"
            if answer_map:
                return answer_map
        return {}

    def _cache_get(self, normalized_q):
        cached = self._lookup_cache.get(normalized_q, None)
        if cached is None:
            return None
        self._lookup_cache.move_to_end(normalized_q)
        return cached

    def _cache_put(self, normalized_q, value):
        self._lookup_cache[normalized_q] = value
        self._lookup_cache.move_to_end(normalized_q)
        while len(self._lookup_cache) > self._lookup_cache_limit:
            self._lookup_cache.popitem(last=False)

    def _keyword_filter(self, query_kw, top_n=30):
        """关键词粗筛：返回Jaccard相似度前N的候选项索引"""
        scored = []
        for idx, (kw_set, _, _) in enumerate(self._keyword_index):
            if not kw_set or not query_kw:
                scored.append((idx, 0))
                continue
            intersection = len(query_kw & kw_set)
            union = len(query_kw | kw_set)
            if union == 0:
                scored.append((idx, 0))
                continue
            jaccard = intersection / union
            scored.append((idx, jaccard))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [idx for idx, s in scored[:top_n] if s > 0]

    def _keyword_filter_title(self, query_kw, top_n=30):
        """题干关键词粗筛"""
        scored = []
        for idx, (kw_set, _, _, _) in enumerate(self._title_index):
            if not kw_set or not query_kw:
                scored.append((idx, 0))
                continue
            intersection = len(query_kw & kw_set)
            union = len(query_kw | kw_set)
            if union == 0:
                scored.append((idx, 0))
                continue
            jaccard = intersection / union
            scored.append((idx, jaccard))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [idx for idx, s in scored[:top_n] if s > 0]

    @staticmethod
    def _fast_ratio(a: str, b: str) -> float:
        """快速相似度：先用quick_ratio预筛，仅达标才计算完整ratio"""
        sm = SequenceMatcher(None, a, b)
        if sm.real_quick_ratio() < 0.55:
            return 0.0
        if sm.quick_ratio() < 0.65:
            return 0.0
        return sm.ratio()

    @staticmethod
    def _levenshtein_ratio(a: str, b: str) -> float:
        """编辑距离相似度：(1 - 编辑距离/max_len)，对OCR字符级错字更宽容"""
        la, lb = len(a), len(b)
        if la == 0 and lb == 0:
            return 1.0
        if la == 0 or lb == 0:
            return 0.0
        max_len = max(la, lb)
        prev = list(range(lb + 1))
        for i in range(1, la + 1):
            curr = [i]
            ca = a[i - 1]
            for j in range(1, lb + 1):
                cost = 0 if ca == b[j - 1] else 1
                curr.append(min(
                    prev[j] + 1,
                    curr[j - 1] + 1,
                    prev[j - 1] + cost,
                ))
            prev = curr
        return 1.0 - prev[lb] / max_len

    def _fuzzy_find(self, normalized_q, use_length_gate=True):
        """多策略模糊匹配：全文+题干+局部子串+编辑距离，兼顾速度与召回"""
        if not self._keyword_index:
            best_answer = None
            best_score = 0.0
            q_len = len(normalized_q)
            max_len_gap = max(8, int(q_len * 0.4))
            for key, answer in self._question_items:
                if use_length_gate and abs(len(key) - q_len) > max_len_gap:
                    continue
                score = SequenceMatcher(None, key, normalized_q).ratio()
                if score > best_score:
                    best_score = score
                    best_answer = answer
            if best_score >= 0.85:
                return best_answer
            return None

        query_kw = self._extract_keywords(normalized_q)
        q_title_only = self._extract_title_only(normalized_q)
        q_title_kw = self._extract_keywords(q_title_only)
        q_len = len(normalized_q)
        max_len_gap = max(8, int(q_len * 0.4))

        candidate_indices = self._keyword_filter(query_kw, top_n=50)
        candidate_set = set(candidate_indices)

        best_answer = None
        best_score = 0.0

        def try_candidates(indices, field_getter, item_getter=None):
            nonlocal best_answer, best_score
            for idx in indices:
                if use_length_gate:
                    key = self._all_items[idx][0]
                    if abs(len(key) - q_len) > max_len_gap:
                        continue
                field = field_getter(idx)
                if not field:
                    continue
                score = self._fast_ratio(field, normalized_q)
                if score > best_score:
                    best_score = score
                    best_answer = (item_getter(idx) if item_getter else self._all_items[idx][1])

        try_candidates(candidate_indices, lambda i: self._keyword_index[i][1])

        if best_score < 0.80 and q_title_kw and self._title_index:
            title_candidates = self._keyword_filter_title(q_title_kw, top_n=30)
            for ti in title_candidates:
                if ti in candidate_set:
                    continue
                candidate_set.add(ti)
            title_only_indices = [ti for ti in title_candidates if ti not in candidate_indices]
            try_candidates(title_only_indices, lambda i: self._title_index[i][1])

        if best_score >= 0.80:
            return best_answer

        if use_length_gate:
            for idx in candidate_indices:
                _, q_text, _ = self._keyword_index[idx]
                score = SequenceMatcher(None, q_text, normalized_q).ratio()
                if score > best_score:
                    best_score = score
                    best_answer = self._all_items[idx][1]

        if best_score >= 0.75:
            return best_answer

        if self._title_index and q_title_only:
            title_candidates_full = self._keyword_filter_title(q_title_kw, top_n=80)
            for ti in title_candidates_full:
                if ti in candidate_set:
                    continue
                _, title_text, _, _ = self._title_index[ti]
                score = SequenceMatcher(None, title_text, q_title_only).ratio()
                if score > best_score:
                    best_score = score
                    best_answer = self._all_items[ti][1]

        if best_score >= 0.72:
            return best_answer

        if len(normalized_q) >= 15:
            for idx in candidate_indices:
                key = self._all_items[idx][0]
                if normalized_q in key or key in normalized_q:
                    best_score = max(best_score, 0.85)
                    best_answer = self._all_items[idx][1]
                    break

        if len(normalized_q) >= 10:
            def _lev_try(indices, field_getter):
                nonlocal best_answer, best_score
                for idx in indices:
                    field = field_getter(idx)
                    if not field:
                        continue
                    score = self._levenshtein_ratio(field, normalized_q)
                    if score > best_score:
                        best_score = score
                        best_answer = self._all_items[idx][1]
            _lev_try(candidate_indices, lambda i: self._keyword_index[i][1])
            if best_score < 0.78 and q_title_kw and self._title_index:
                all_title = [ti for ti in self._keyword_filter_title(q_title_kw, top_n=80) if ti not in candidate_set]
                _lev_try(all_title, lambda i: self._title_index[i][1])

        if best_score >= 0.78:
            return best_answer

        ocr_fixed = self._ocr_normalize(normalized_q)
        if ocr_fixed != normalized_q:
            return self._fuzzy_find(ocr_fixed, use_length_gate=use_length_gate)

        return None
    
    def find_answer(self, question, allow_fuzzy: bool = True):
        """查找答案，支持精确匹配；可选启用模糊匹配"""
        if not self.loaded:
            return None
        
        normalized_q = OCRProcessor.normalize_text(question)
        if not normalized_q:
            return None

        cached = self._cache_get(normalized_q)
        if cached is not None:
            return None if cached is self._MISS else cached
        
        if normalized_q in self.questions:
            ans = self.questions[normalized_q]
            self._cache_put(normalized_q, ans)
            return ans

        if not allow_fuzzy:
            self._cache_put(normalized_q, self._MISS)
            return None

        ans = self._fuzzy_find(normalized_q, use_length_gate=True)
        if ans is None:
            ans = self._fuzzy_find(normalized_q, use_length_gate=False)
        self._cache_put(normalized_q, ans if ans is not None else self._MISS)
        if ans is not None:
            return ans
        return None
    
    def size(self):
        return len(self._all_items)
    
    def clear(self):
        with self.lock:
            self.questions.clear()
            self._all_items = []
            self._question_items = []
            self._keyword_index = []
            self._title_index = []
            self._lookup_cache.clear()
            self.loaded = False
            self.file_path = None
