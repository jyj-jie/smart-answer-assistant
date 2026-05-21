"""
性能监控模块
"""
import time
import threading
import statistics
from collections import deque, defaultdict
from functools import wraps
from typing import Dict, List, Any, Callable, Optional
from logger_setup import get_logger

logger = get_logger(__name__)


class PerformanceMetrics:
    """性能指标收集器"""
    
    def __init__(self, max_history: int = 1000):
        self.max_history = max_history
        self.metrics = defaultdict(lambda: deque(maxlen=max_history))
        self.counters = defaultdict(int)
        self.lock = threading.RLock()
    
    def record_metric(self, name: str, value: float, tags: Dict[str, str] = None):
        """记录指标"""
        with self.lock:
            self.metrics[name].append({
                'value': value,
                'timestamp': time.time(),
                'tags': tags or {}
            })
    
    def increment_counter(self, name: str, value: int = 1, tags: Dict[str, str] = None):
        """增加计数器"""
        with self.lock:
            key = f"{name}_{str(tags)}" if tags else name
            self.counters[key] += value
    
    def get_metric_stats(self, name: str) -> Dict[str, Any]:
        """获取指标统计"""
        with self.lock:
            if name not in self.metrics or not self.metrics[name]:
                return {}
            
            values = [m['value'] for m in self.metrics[name]]
            
            return {
                'count': len(values),
                'min': min(values),
                'max': max(values),
                'avg': statistics.mean(values),
                'median': statistics.median(values),
                'latest': values[-1] if values else None,
                'sum': sum(values)
            }
    
    def get_all_metrics(self) -> Dict[str, Dict[str, Any]]:
        """获取所有指标"""
        with self.lock:
            result = {}
            for name in self.metrics:
                result[name] = self.get_metric_stats(name)
            return result
    
    def get_counters(self) -> Dict[str, int]:
        """获取所有计数器"""
        with self.lock:
            return dict(self.counters)
    
    def reset_metrics(self, name: str = None):
        """重置指标"""
        with self.lock:
            if name:
                if name in self.metrics:
                    self.metrics[name].clear()
                # 重置相关计数器
                keys_to_remove = [k for k in self.counters.keys() if k.startswith(name)]
                for key in keys_to_remove:
                    del self.counters[key]
            else:
                self.metrics.clear()
                self.counters.clear()


class PerformanceTimer:
    """性能计时器上下文管理器"""
    
    def __init__(self, metrics: PerformanceMetrics, name: str, 
                 tags: Dict[str, str] = None, auto_record: bool = True):
        self.metrics = metrics
        self.name = name
        self.tags = tags
        self.auto_record = auto_record
        self.start_time = None
        self.end_time = None
        self.duration = None
    
    def __enter__(self):
        self.start_time = time.time()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.end_time = time.time()
        self.duration = self.end_time - self.start_time
        
        if self.auto_record:
            self.metrics.record_metric(f"{self.name}_duration", self.duration, self.tags)
            
            # 记录错误
            if exc_type is not None:
                self.metrics.increment_counter(f"{self.name}_errors", tags=self.tags)
    
    def get_duration(self) -> float:
        """获取执行时间"""
        return self.duration if self.duration is not None else 0.0


class PerformanceMonitor:
    """性能监控器"""
    
    def __init__(self):
        self.metrics = PerformanceMetrics()
        self.timers = {}
        self.lock = threading.RLock()
        self.logger = get_logger("PERFORMANCE")
        
        # 启动性能报告线程
        self._report_thread = None
        self._running = False
    
    def start_monitoring(self, report_interval: float = 60.0):
        """开始性能监控"""
        if self._running:
            return
        
        self._running = True
        self._report_thread = threading.Thread(
            target=self._report_loop, 
            args=(report_interval,),
            daemon=True
        )
        self._report_thread.start()
        self.logger.info("性能监控已启动")
    
    def stop_monitoring(self):
        """停止性能监控"""
        self._running = False
        if self._report_thread:
            self._report_thread.join(timeout=5)
        self.logger.info("性能监控已停止")
    
    def increment_counter(self, name: str, value: int = 1, tags: Dict[str, str] = None):
        """增加计数器的便捷方法"""
        self.metrics.increment_counter(name, value, tags)
    
    def time_function(self, name: str = None, tags: Dict[str, str] = None):
        """函数执行时间装饰器"""
        def decorator(func: Callable):
            metric_name = name or f"{func.__module__}.{func.__name__}"
            
            @wraps(func)
            def wrapper(*args, **kwargs):
                with PerformanceTimer(self.metrics, metric_name, tags):
                    try:
                        result = func(*args, **kwargs)
                        self.metrics.increment_counter(f"{metric_name}_success", tags=tags)
                        return result
                    except Exception as e:
                        self.metrics.increment_counter(f"{metric_name}_errors", tags=tags)
                        self.logger.error(f"函数执行错误 {metric_name}: {e}")
                        raise
            return wrapper
        return decorator
    
    def record_api_call(self, api_name: str, duration: float, success: bool, 
                       status_code: int = None):
        """记录API调用"""
        tags = {'api_name': api_name}
        self.metrics.record_metric(f"api_call_duration", duration, tags)
        
        if success:
            self.metrics.increment_counter("api_success", tags)
        else:
            self.metrics.increment_counter("api_errors", tags)
            if status_code:
                tags['status_code'] = str(status_code)
                self.metrics.increment_counter("api_errors_by_status", tags)
    
    def record_ocr_operation(self, operation: str, duration: float, 
                           text_length: int, success: bool):
        """记录OCR操作"""
        tags = {
            'operation': operation,
            'success': str(success)
        }
        self.metrics.record_metric("ocr_duration", duration, tags)
        self.metrics.record_metric("ocr_text_length", text_length, tags)
        
        if success:
            self.metrics.increment_counter("ocr_success", tags)
        else:
            self.metrics.increment_counter("ocr_errors", tags)
    
    def record_cache_operation(self, operation: str, cache_size: int, hit: bool = None):
        """记录缓存操作"""
        tags = {'operation': operation}
        self.metrics.record_metric("cache_size", cache_size, tags)
        
        if hit is not None:
            tags['hit'] = str(hit)
            if hit:
                self.metrics.increment_counter("cache_hits", tags)
            else:
                self.metrics.increment_counter("cache_misses", tags)
    
    def record_memory_usage(self, memory_mb: float, threshold_mb: float = None):
        """记录内存使用"""
        tags = {}
        if threshold_mb and memory_mb > threshold_mb:
            tags['warning'] = 'true'
            self.metrics.increment_counter("memory_warnings")
        
        self.metrics.record_metric("memory_usage_mb", memory_mb, tags)
    
    def get_performance_report(self) -> Dict[str, Any]:
        """获取性能报告"""
        report = {
            'timestamp': time.time(),
            'metrics': self.metrics.get_all_metrics(),
            'counters': self.metrics.get_counters()
        }
        
        # 添加关键性能指标
        report['kpi'] = self._calculate_kpi()
        
        return report
    
    def _calculate_kpi(self) -> Dict[str, Any]:
        """计算关键性能指标"""
        kpi = {}
        
        # API性能
        api_stats = self.metrics.get_metric_stats("api_call_duration")
        if api_stats:
            kpi['api'] = {
                'avg_response_time': api_stats['avg'],
                'success_rate': self._calculate_success_rate("api_success", "api_errors")
            }
        
        # OCR性能
        ocr_stats = self.metrics.get_metric_stats("ocr_duration")
        if ocr_stats:
            kpi['ocr'] = {
                'avg_processing_time': ocr_stats['avg'],
                'success_rate': self._calculate_success_rate("ocr_success", "ocr_errors")
            }
        
        # 缓存性能
        cache_hits = self.metrics.counters.get("cache_hits", 0)
        cache_misses = self.metrics.counters.get("cache_misses", 0)
        total_cache_ops = cache_hits + cache_misses
        if total_cache_ops > 0:
            kpi['cache'] = {
                'hit_rate': cache_hits / total_cache_ops * 100,
                'total_operations': total_cache_ops
            }
        
        # 内存性能
        memory_stats = self.metrics.get_metric_stats("memory_usage_mb")
        if memory_stats:
            kpi['memory'] = {
                'avg_usage_mb': memory_stats['avg'],
                'peak_usage_mb': memory_stats['max'],
                'warnings': self.metrics.counters.get("memory_warnings", 0)
            }
        
        return kpi
    
    def _calculate_success_rate(self, success_counter: str, error_counter: str) -> float:
        """计算成功率"""
        success = self.metrics.counters.get(success_counter, 0)
        errors = self.metrics.counters.get(error_counter, 0)
        total = success + errors
        
        if total == 0:
            return 0.0
        
        return success / total * 100
    
    def _report_loop(self, interval: float):
        """性能报告循环"""
        while self._running:
            try:
                report = self.get_performance_report()
                self.logger.info(f"性能报告: {report['kpi']}")
                
                # 检查性能警告
                self._check_performance_warnings(report)
                
            except Exception as e:
                self.logger.error(f"性能报告生成失败: {e}")
            
            # 等待下次报告
            for _ in range(int(interval * 10)):
                if not self._running:
                    break
                time.sleep(0.1)
    
    def _check_performance_warnings(self, report: Dict[str, Any]):
        """检查性能警告"""
        kpi = report.get('kpi', {})
        
        # API响应时间警告
        if 'api' in kpi and kpi['api']['avg_response_time'] > 3.0:
            self.logger.warning(f"API响应时间过长: {kpi['api']['avg_response_time']:.2f}秒")
        
        # OCR处理时间警告
        if 'ocr' in kpi and kpi['ocr']['avg_processing_time'] > 2.0:
            self.logger.warning(f"OCR处理时间过长: {kpi['ocr']['avg_processing_time']:.2f}秒")
        
        # 缓存命中率警告
        if 'cache' in kpi and kpi['cache']['hit_rate'] < 50:
            self.logger.warning(f"缓存命中率过低: {kpi['cache']['hit_rate']:.1f}%")
        
        # 内存使用警告
        if 'memory' in kpi and kpi['memory']['warnings'] > 0:
            self.logger.warning(f"内存使用警告次数: {kpi['memory']['warnings']}")


# 全局性能监控器实例
performance_monitor = PerformanceMonitor()

# 便捷装饰器
def monitor_performance(name: str = None, tags: Dict[str, str] = None):
    """性能监控装饰器"""
    return performance_monitor.time_function(name, tags)

def time_operation(name: str, tags: Dict[str, str] = None):
    """操作计时装饰器"""
    return performance_monitor.time_function(name, tags)
