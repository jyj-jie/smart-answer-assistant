"""
缓存管理模块
"""
import json
import os
import threading
from collections import OrderedDict
from difflib import SequenceMatcher
from typing import Optional, Dict


class LRUCache:
    """线程安全的LRU缓存实现"""
    def __init__(self, max_size=300):
        self.max_size = max_size
        self.cache = OrderedDict()
        self.lock = threading.Lock()
    
    def get(self, key):
        with self.lock:
            if key in self.cache:
                # 移动到末尾（最近使用）
                value = self.cache.pop(key)
                self.cache[key] = value
                return value
            return None
    
    def put(self, key, value):
        with self.lock:
            if key in self.cache:
                # 更新现有项
                self.cache.pop(key)
            elif len(self.cache) >= self.max_size:
                # 删除最久未使用的项
                self.cache.popitem(last=False)
            self.cache[key] = value
    
    def size(self):
        with self.lock:
            return len(self.cache)
    
    def clear(self):
        with self.lock:
            self.cache.clear()
    
    def to_dict(self):
        with self.lock:
            return dict(self.cache)
    
    def from_dict(self, data):
        with self.lock:
            self.cache.clear()
            # 按顺序恢复，保持LRU特性
            for key, value in data.items():
                if len(self.cache) < self.max_size:
                    self.cache[key] = value


class CacheManager:
    """缓存管理器"""
    def __init__(self, cache_path: str = None, max_size: int = 300):
        self.cache_path = cache_path or os.path.join(os.path.dirname(__file__), "cache.json")
        self._qa_cache = LRUCache(max_size)
        self.load_cache()
    
    def load_cache(self):
        """加载持久化缓存"""
        if os.path.exists(self.cache_path):
            try:
                with open(self.cache_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._qa_cache.from_dict(data)
                return self._qa_cache.size()
            except Exception as e:
                raise Exception(f"加载缓存失败：{e}")
        return 0
    
    def save_cache(self):
        """保存缓存到文件"""
        try:
            data = self._qa_cache.to_dict()
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            raise Exception(f"保存缓存失败：{e}")
    
    def get_cached_answer(self, question: str) -> Optional[str]:
        """获取缓存的答案"""
        # 精确匹配
        exact = self._qa_cache.get(question)
        if exact:
            return exact
        
        # 近似匹配
        best_key = None
        best_score = 0.0
        cache_data = self._qa_cache.to_dict()
        for key in list(cache_data.keys())[-100:]:  # 搜索最近100项
            score = SequenceMatcher(None, key, question).ratio()
            if score > best_score:
                best_score = score
                best_key = key
        
        if best_key and best_score >= 0.8:
            return self._qa_cache.get(best_key)
        return None
    
    def set_cached_answer(self, question: str, answer: str):
        """缓存答案"""
        self._qa_cache.put(question, answer)
    
    def clear_cache(self):
        """清空缓存"""
        self._qa_cache.clear()
    
    def get_cache_size(self) -> int:
        """获取缓存大小"""
        return self._qa_cache.size()
