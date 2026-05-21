"""
增强缓存系统
支持有效期、智能匹配、分层缓存和预热功能
"""
import json
import os
import time
import threading
import sqlite3
from collections import OrderedDict
from difflib import SequenceMatcher
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass
from logger_setup import get_logger

logger = get_logger(__name__)


@dataclass
class CacheItem:
    """缓存项数据结构"""
    answer: str
    timestamp: float
    access_count: int = 0
    last_access: float = 0.0
    source: str = "api"  # api, bank, prediction
    
    def is_expired(self, ttl_hours: int = 24) -> bool:
        """检查是否过期"""
        return time.time() - self.timestamp > (ttl_hours * 3600)
    
    def update_access(self):
        """更新访问信息"""
        self.access_count += 1
        self.last_access = time.time()


class TextSimilarity:
    """文本相似度计算器"""
    
    @staticmethod
    def normalize_text(text: str) -> str:
        """文本标准化"""
        import re
        # 移除多余空格和特殊字符
        text = re.sub(r'\s+', ' ', text.strip())
        # 移除标点符号（保留基本格式）
        text = re.sub(r'[^\w\s\u4e00-\u9fff]', '', text)
        return text.lower()
    
    @staticmethod
    def calculate_similarity(text1: str, text2: str) -> float:
        """计算文本相似度"""
        norm1 = TextSimilarity.normalize_text(text1)
        norm2 = TextSimilarity.normalize_text(text2)
        
        # 使用SequenceMatcher计算基础相似度
        base_score = SequenceMatcher(None, norm1, norm2).ratio()
        
        # 关键词匹配加分
        keywords1 = set(norm1.split())
        keywords2 = set(norm2.split())
        if keywords1 and keywords2:
            keyword_score = len(keywords1 & keywords2) / len(keywords1 | keywords2)
            # 加权平均，关键词匹配占30%
            final_score = base_score * 0.7 + keyword_score * 0.3
        else:
            final_score = base_score
            
        return final_score
    
    @staticmethod
    def find_best_match(question: str, cache_keys: List[str], min_similarity: float = 0.75) -> Tuple[Optional[str], float]:
        """找到最佳匹配"""
        best_key = None
        best_score = 0.0
        
        for key in cache_keys:
            score = TextSimilarity.calculate_similarity(question, key)
            if score > best_score and score >= min_similarity:
                best_score = score
                best_key = key
                
        return best_key, best_score


class MemoryCache:
    """内存缓存层"""
    
    def __init__(self, max_size: int = 200, ttl_hours: int = 24):
        self.max_size = max_size
        self.ttl_hours = ttl_hours
        self.cache: OrderedDict[str, CacheItem] = OrderedDict()
        self.lock = threading.RLock()
        self.stats = {'hits': 0, 'misses': 0, 'evictions': 0}
    
    def get(self, key: str) -> Optional[CacheItem]:
        """获取缓存项"""
        with self.lock:
            if key in self.cache:
                item = self.cache.pop(key)
                
                # 检查过期
                if item.is_expired(self.ttl_hours):
                    self.stats['misses'] += 1
                    return None
                
                # 更新访问信息并移到末尾
                item.update_access()
                self.cache[key] = item
                self.stats['hits'] += 1
                return item
                
            self.stats['misses'] += 1
            return None
    
    def put(self, key: str, item: CacheItem):
        """存储缓存项"""
        with self.lock:
            # 如果存在，先删除旧的
            if key in self.cache:
                old_item = self.cache.pop(key)
            
            # 检查容量限制
            while len(self.cache) >= self.max_size:
                oldest_key, oldest_item = self.cache.popitem(last=False)
                self.stats['evictions'] += 1
                logger.debug(f"内存缓存淘汰: {oldest_key}")
            
            self.cache[key] = item
    
    def find_similar(self, question: str, min_similarity: float = 0.75) -> Optional[CacheItem]:
        """查找相似题目"""
        with self.lock:
            keys = list(self.cache.keys())[-50:]  # 搜索最近50项
            best_key, score = TextSimilarity.find_best_match(question, keys, min_similarity)
            
            if best_key:
                item = self.cache.get(best_key)
                if item and not item.is_expired(self.ttl_hours):
                    item.update_access()
                    # 移到末尾
                    self.cache.pop(best_key)
                    self.cache[best_key] = item
                    self.stats['hits'] += 1
                    return item
                    
            self.stats['misses'] += 1
            return None
    
    def clear(self):
        """清空缓存"""
        with self.lock:
            self.cache.clear()
            self.stats = {'hits': 0, 'misses': 0, 'evictions': 0}
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        with self.lock:
            total = self.stats['hits'] + self.stats['misses']
            hit_rate = self.stats['hits'] / total if total > 0 else 0
            return {
                **self.stats,
                'size': len(self.cache),
                'hit_rate': hit_rate
            }


class DiskCache:
    """磁盘缓存层"""
    
    def __init__(self, db_path: str = None, ttl_hours: int = 168):  # 默认7天
        self.db_path = db_path or os.path.join(os.path.dirname(__file__), "cache.db")
        self.ttl_hours = ttl_hours
        self.lock = threading.RLock()
        self._init_db()
    
    def _init_db(self):
        """初始化数据库"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS cache (
                        key TEXT PRIMARY KEY,
                        answer TEXT NOT NULL,
                        timestamp REAL NOT NULL,
                        access_count INTEGER DEFAULT 0,
                        last_access REAL DEFAULT 0,
                        source TEXT DEFAULT 'api'
                    )
                ''')
                conn.execute('CREATE INDEX IF NOT EXISTS idx_timestamp ON cache(timestamp)')
                conn.execute('CREATE INDEX IF NOT EXISTS idx_last_access ON cache(last_access)')
                conn.commit()
            finally:
                conn.close()
    
    def get(self, key: str) -> Optional[CacheItem]:
        """获取缓存项"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.execute(
                    'SELECT answer, timestamp, access_count, last_access, source '
                    'FROM cache WHERE key = ?',
                    (key,)
                )
                row = cursor.fetchone()
                
                if row:
                    item = CacheItem(
                        answer=row[0],
                        timestamp=row[1],
                        access_count=row[2],
                        last_access=row[3],
                        source=row[4]
                    )
                    
                    # 检查过期
                    if item.is_expired(self.ttl_hours):
                        self._delete(key)
                        return None
                    
                    # 更新访问信息
                    self._update_access(key, item)
                    return item
                    
            finally:
                conn.close()
        return None
    
    def put(self, key: str, item: CacheItem):
        """存储缓存项"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute('''
                    INSERT OR REPLACE INTO cache 
                    (key, answer, timestamp, access_count, last_access, source)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (key, item.answer, item.timestamp, 
                      item.access_count, item.last_access, item.source))
                conn.commit()
            finally:
                conn.close()
    
    def find_similar(self, question: str, min_similarity: float = 0.7, limit: int = 20) -> Optional[CacheItem]:
        """查找相似题目"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                # 获取最近的缓存项
                cursor = conn.execute(
                    'SELECT key, answer, timestamp, access_count, last_access, source '
                    'FROM cache ORDER BY last_access DESC LIMIT ?',
                    (limit,)
                )
                rows = cursor.fetchall()
                
                if rows:
                    cache_keys = [row[0] for row in rows]
                    best_key, score = TextSimilarity.find_best_match(question, cache_keys, min_similarity)
                    
                    if best_key:
                        for row in rows:
                            if row[0] == best_key:
                                item = CacheItem(
                                    answer=row[1],
                                    timestamp=row[2],
                                    access_count=row[3],
                                    last_access=row[4],
                                    source=row[5]
                                )
                                
                                if not item.is_expired(self.ttl_hours):
                                    self._update_access(best_key, item)
                                    return item
                                break
                                
            finally:
                conn.close()
        return None
    
    def _update_access(self, key: str, item: CacheItem):
        """更新访问信息"""
        item.update_access()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                'UPDATE cache SET access_count = ?, last_access = ? WHERE key = ?',
                (item.access_count, item.last_access, key)
            )
            conn.commit()
        finally:
            conn.close()
    
    def _delete(self, key: str):
        """删除缓存项"""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('DELETE FROM cache WHERE key = ?', (key,))
            conn.commit()
        finally:
            conn.close()
    
    def cleanup_expired(self):
        """清理过期缓存"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cutoff_time = time.time() - (self.ttl_hours * 3600)
                cursor = conn.execute(
                    'DELETE FROM cache WHERE timestamp < ?',
                    (cutoff_time,)
                )
                deleted_count = cursor.rowcount
                conn.commit()
                if deleted_count > 0:
                    logger.info(f"清理过期磁盘缓存: {deleted_count}项")
                return deleted_count
            finally:
                conn.close()
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.execute('SELECT COUNT(*) FROM cache')
                total_count = cursor.fetchone()[0]
                
                cursor = conn.execute('SELECT COUNT(*) FROM cache WHERE timestamp < ?', 
                                    (time.time() - (self.ttl_hours * 3600),))
                expired_count = cursor.fetchone()[0]
                
                return {
                    'total_items': total_count,
                    'expired_items': expired_count,
                    'valid_items': total_count - expired_count
                }
            finally:
                conn.close()


class EnhancedCacheSystem:
    """增强缓存系统主类"""
    
    def __init__(self, memory_size: int = 200, disk_ttl_hours: int = 168, 
                 memory_ttl_hours: int = 24):
        self.memory_cache = MemoryCache(memory_size, memory_ttl_hours)
        self.disk_cache = DiskCache(ttl_hours=disk_ttl_hours)
        self.lock = threading.RLock()
        
        # 定期清理过期缓存
        self._start_cleanup_thread()
    
    def get_answer(self, question: str, allow_similar: bool = False) -> Optional[str]:
        """获取答案（多层查找）
        默认仅做精确匹配，避免相似题串答造成错误命中。
        """
        # 1. 内存缓存精确匹配
        item = self.memory_cache.get(question)
        if item:
            return item.answer

        # 2. 磁盘缓存精确匹配
        item = self.disk_cache.get(question)
        if item:
            # 提升到内存缓存
            self.memory_cache.put(question, item)
            return item.answer

        if not allow_similar:
            return None

        # 3. 内存缓存相似匹配（可选）
        item = self.memory_cache.find_similar(question)
        if item:
            # 提升到内存缓存
            self.memory_cache.put(question, item)
            return item.answer

        # 4. 磁盘缓存相似匹配（可选）
        item = self.disk_cache.find_similar(question)
        if item:
            # 提升到内存缓存
            self.memory_cache.put(question, item)
            return item.answer
        
        return None
    
    def set_answer(self, question: str, answer: str, source: str = "api"):
        """存储答案"""
        item = CacheItem(
            answer=answer,
            timestamp=time.time(),
            access_count=1,
            last_access=time.time(),
            source=source
        )
        
        # 存储到内存和磁盘
        self.memory_cache.put(question, item)
        self.disk_cache.put(question, item)
    
    def preload_common_questions(self, questions: List[Tuple[str, str]]):
        """预加载常见题目"""
        logger.info(f"开始预加载 {len(questions)} 道常见题目")
        loaded_count = 0
        
        for question, answer in questions:
            try:
                item = CacheItem(
                    answer=answer,
                    timestamp=time.time(),
                    access_count=1,
                    last_access=time.time(),
                    source="preloaded"
                )
                self.memory_cache.put(question, item)
                self.disk_cache.put(question, item)
                loaded_count += 1
            except Exception as e:
                logger.error(f"预加载题目失败: {e}")
        
        logger.info(f"预加载完成，成功加载 {loaded_count} 道题目")
    
    def _start_cleanup_thread(self):
        """启动清理线程"""
        def cleanup_loop():
            while True:
                try:
                    time.sleep(3600)  # 每小时清理一次
                    self.disk_cache.cleanup_expired()
                except Exception as e:
                    logger.error(f"缓存清理失败: {e}")
        
        thread = threading.Thread(target=cleanup_loop, daemon=True)
        thread.start()
    
    def get_stats(self) -> Dict:
        """获取系统统计信息"""
        return {
            'memory_cache': self.memory_cache.get_stats(),
            'disk_cache': self.disk_cache.get_stats()
        }
    
    def clear_all(self):
        """清空所有缓存"""
        self.memory_cache.clear()
        with self.disk_cache.lock:
            conn = sqlite3.connect(self.disk_cache.db_path)
            try:
                conn.execute('DELETE FROM cache')
                conn.commit()
            finally:
                conn.close()
        logger.info("已清空所有缓存")
