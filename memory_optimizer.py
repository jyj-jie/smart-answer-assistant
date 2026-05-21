"""
内存优化模块
"""
import gc
import time
import weakref
import threading
from collections import OrderedDict
from typing import Any, Dict, Optional, Callable
from PIL import Image
from logger_setup import get_logger

logger = get_logger(__name__)


class WeakValueCache:
    """弱引用缓存，自动清理不再使用的对象"""
    
    def __init__(self, max_size: int = 100):
        self.max_size = max_size
        self._cache: Dict[str, weakref.ref] = {}
        self._lock = threading.RLock()
        self._stats = {'hits': 0, 'misses': 0, 'evictions': 0}
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存对象"""
        with self._lock:
            ref = self._cache.get(key)
            if ref is None:
                self._stats['misses'] += 1
                return None
            
            obj = ref()
            if obj is None:
                # 对象已被垃圾回收
                del self._cache[key]
                self._stats['misses'] += 1
                return None
            
            self._stats['hits'] += 1
            return obj
    
    def put(self, key: str, obj: Any):
        """存储对象到缓存"""
        with self._lock:
            # 如果缓存已满，清理最旧的项
            if len(self._cache) >= self.max_size:
                self._evict_oldest()
            
            self._cache[key] = weakref.ref(obj)
    
    def _evict_oldest(self):
        """清理最旧的缓存项"""
        # 找到第一个无效的引用或最旧的项
        keys_to_remove = []
        for key in list(self._cache.keys()):
            ref = self._cache[key]
            if ref() is None:
                keys_to_remove.append(key)
        
        # 如果没有无效引用，删除第一个
        if not keys_to_remove and self._cache:
            keys_to_remove.append(next(iter(self._cache)))
        
        for key in keys_to_remove:
            del self._cache[key]
            self._stats['evictions'] += 1
    
    def clear(self):
        """清空缓存"""
        with self._lock:
            self._cache.clear()
            gc.collect()
    
    def get_stats(self) -> Dict[str, int]:
        """获取缓存统计"""
        with self._lock:
            return self._stats.copy()


class ImageMemoryPool:
    """图像内存池，减少频繁的内存分配"""
    
    def __init__(self, pool_size: int = 10):
        self.pool_size = pool_size
        self._pool: OrderedDict[str, Image.Image] = OrderedDict()
        self._lock = threading.RLock()
        self._usage_count = {}
    
    def get_image(self, image_id: str, creator: Callable[[], Image.Image]) -> Image.Image:
        """获取图像，如果不存在则创建"""
        with self._lock:
            if image_id in self._pool:
                # 移动到末尾（最近使用）
                img = self._pool.pop(image_id)
                self._pool[image_id] = img
                self._usage_count[image_id] = self._usage_count.get(image_id, 0) + 1
                return img.copy()  # 返回副本避免修改
            
            # 创建新图像
            img = creator()
            
            # 如果池已满，移除最旧的
            if len(self._pool) >= self.pool_size:
                oldest_id = next(iter(self._pool))
                del self._pool[oldest_id]
                self._usage_count.pop(oldest_id, None)
                logger.debug(f"图像池已满，移除最旧图像: {oldest_id}")
            
            self._pool[image_id] = img
            self._usage_count[image_id] = 1
            return img.copy()
    
    def clear(self):
        """清空图像池"""
        with self._lock:
            self._pool.clear()
            self._usage_count.clear()
            gc.collect()
    
    def get_pool_info(self) -> Dict[str, Any]:
        """获取池信息"""
        with self._lock:
            return {
                'pool_size': len(self._pool),
                'max_pool_size': self.pool_size,
                'usage_count': self._usage_count.copy()
            }


class MemoryMonitor:
    """内存监控器"""
    
    def __init__(self, check_interval: float = 30.0):
        self.check_interval = check_interval
        self._running = False
        self._thread = None
        self._callbacks = []
        self._stats = {
            'gc_collections': 0,
            'memory_warnings': 0,
            'last_check': None
        }
    
    def add_callback(self, callback: Callable[[Dict[str, Any]], None]):
        """添加内存监控回调"""
        self._callbacks.append(callback)
    
    def start_monitoring(self):
        """开始内存监控"""
        if self._running:
            return
        
        self._running = True
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._thread.start()
        logger.info("内存监控已启动")
    
    def stop_monitoring(self):
        """停止内存监控"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("内存监控已停止")
    
    def _monitor_loop(self):
        """监控循环"""
        import psutil
        import os
        
        process = psutil.Process(os.getpid())
        
        while self._running:
            try:
                # 获取内存信息
                memory_info = process.memory_info()
                memory_percent = process.memory_percent()
                
                stats = {
                    'rss_mb': memory_info.rss / (1024 * 1024),
                    'vms_mb': memory_info.vms / (1024 * 1024),
                    'percent': memory_percent,
                    'gc_counts': gc.get_count(),
                    'timestamp': time.time()
                }
                
                self._stats['last_check'] = stats
                
                # 内存警告阈值
                if memory_percent > 80:  # 超过80%内存使用
                    self._stats['memory_warnings'] += 1
                    logger.warning(f"内存使用率过高: {memory_percent:.1f}%")
                    
                    # 强制垃圾回收
                    collected = gc.collect()
                    logger.info(f"强制垃圾回收，清理了 {collected} 个对象")
                
                # 调用回调函数
                for callback in self._callbacks:
                    try:
                        callback(stats)
                    except Exception as e:
                        logger.error(f"内存监控回调执行失败: {e}")
                
                # 定期垃圾回收
                gc.collect()
                self._stats['gc_collections'] += 1
                
            except Exception as e:
                logger.error(f"内存监控错误: {e}")
            
            # 等待下次检查
            for _ in range(int(self.check_interval * 10)):
                if not self._running:
                    break
                time.sleep(0.1)
    
    def get_stats(self) -> Dict[str, Any]:
        """获取监控统计"""
        return self._stats.copy()


class OptimizedLRUCache:
    """优化的LRU缓存，支持内存监控"""
    
    def __init__(self, max_size: int = 300, memory_threshold_mb: float = 100.0):
        self.max_size = max_size
        self.memory_threshold = memory_threshold_mb * 1024 * 1024  # 转换为字节
        self.cache = OrderedDict()
        self.lock = threading.RLock()
        self._memory_usage = 0
        self.logger = get_logger(__name__)
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存项"""
        with self.lock:
            if key in self.cache:
                value = self.cache.pop(key)
                self.cache[key] = value
                return value
            return None
    
    def put(self, key: str, value: Any):
        """存储缓存项"""
        with self.lock:
            # 估算内存使用
            value_size = self._estimate_size(value)
            
            # 检查内存阈值
            if self._memory_usage + value_size > self.memory_threshold:
                self._evict_by_memory(value_size)
            
            if key in self.cache:
                # 更新现有项
                old_value = self.cache.pop(key)
                self._memory_usage -= self._estimate_size(old_value)
            elif len(self.cache) >= self.max_size:
                # 删除最久未使用的项
                oldest_key, oldest_value = self.cache.popitem(last=False)
                self._memory_usage -= self._estimate_size(oldest_value)
                self.logger.debug(f"LRU缓存淘汰: {oldest_key}")
            
            self.cache[key] = value
            self._memory_usage += value_size
    
    def _evict_by_memory(self, needed_size: int):
        """根据内存使用淘汰项"""
        while (self.cache and 
               self._memory_usage + needed_size > self.memory_threshold):
            oldest_key, oldest_value = self.cache.popitem(last=False)
            self._memory_usage -= self._estimate_size(oldest_value)
            self.logger.debug(f"内存淘汰: {oldest_key}")
    
    def _estimate_size(self, obj: Any) -> int:
        """估算对象大小"""
        try:
            if isinstance(obj, str):
                return len(obj.encode('utf-8'))
            elif isinstance(obj, (dict, list, tuple)):
                return len(str(obj).encode('utf-8'))
            else:
                return 64  # 默认估算值
        except:
            return 64
    
    def clear(self):
        """清空缓存"""
        with self.lock:
            self.cache.clear()
            self._memory_usage = 0
            gc.collect()
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式，用于缓存持久化"""
        with self.lock:
            return dict(self.cache)
    
    def from_dict(self, data: Dict[str, Any]):
        """从字典加载缓存数据"""
        with self.lock:
            self.cache.clear()
            self._memory_usage = 0
            for key, value in data.items():
                self.cache[key] = value
                self._memory_usage += self._estimate_size(value)
    
    def get_memory_usage(self) -> Dict[str, Any]:
        """获取内存使用信息"""
        with self.lock:
            return {
                'items': len(self.cache),
                'memory_bytes': self._memory_usage,
                'memory_mb': self._memory_usage / (1024 * 1024),
                'threshold_mb': self.memory_threshold / (1024 * 1024)
            }


# 全局实例
image_pool = ImageMemoryPool()
memory_monitor = MemoryMonitor()
