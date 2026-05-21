"""
专业日志系统
"""
import logging
import os
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
from pathlib import Path
from typing import Optional


class ColoredFormatter(logging.Formatter):
    """彩色日志格式化器"""
    
    # 颜色代码
    COLORS = {
        'DEBUG': '\033[36m',    # 青色
        'INFO': '\033[32m',     # 绿色
        'WARNING': '\033[33m',  # 黄色
        'ERROR': '\033[31m',    # 红色
        'CRITICAL': '\033[35m', # 紫色
        'RESET': '\033[0m'      # 重置
    }
    
    def format(self, record):
        # 只在本次格式化中渲染颜色，避免污染其他handler
        original_levelname = getattr(record, "levelname", None)
        try:
            if original_levelname is not None:
                color = self.COLORS.get(original_levelname, self.COLORS['RESET'])
                record.levelname = f"{color}{original_levelname}{self.COLORS['RESET']}"
            return super().format(record)
        finally:
            if original_levelname is not None:
                record.levelname = original_levelname


class LoggerSetup:
    """日志系统设置"""
    
    def __init__(self, app_name: str = "StudyAssistant"):
        self.app_name = app_name
        self.log_dir = Path(__file__).parent / "logs"
        self.log_dir.mkdir(exist_ok=True)
        
        # 日志文件路径
        self.main_log_file = self.log_dir / f"{app_name.lower()}.log"
        self.error_log_file = self.log_dir / f"{app_name.lower()}_error.log"
        self.performance_log_file = self.log_dir / f"{app_name.lower()}_performance.log"
        
        self.loggers = {}
    
    def setup_logger(self, name: str, level: int = logging.INFO, 
                    console_output: bool = True, 
                    file_output: bool = True,
                    error_file: bool = False,
                    performance_file: bool = False) -> logging.Logger:
        """设置日志器"""
        
        if name in self.loggers:
            return self.loggers[name]
        
        logger = logging.getLogger(name)
        logger.setLevel(level)
        
        # 清除现有处理器
        logger.handlers.clear()
        
        # 日志格式
        detailed_format = '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s'
        simple_format = '%(asctime)s - %(levelname)s - %(message)s'
        
        # 控制台输出
        if console_output:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(level)
            
            # 控制台使用彩色格式
            console_formatter = ColoredFormatter(simple_format)
            console_handler.setFormatter(console_formatter)
            logger.addHandler(console_handler)
        
        # 主日志文件
        if file_output:
            file_handler = RotatingFileHandler(
                self.main_log_file,
                maxBytes=10*1024*1024,  # 10MB
                backupCount=5,
                encoding='utf-8'
            )
            file_handler.setLevel(level)
            file_formatter = logging.Formatter(detailed_format)
            file_handler.setFormatter(file_formatter)
            logger.addHandler(file_handler)
        
        # 错误日志文件
        if error_file:
            error_handler = RotatingFileHandler(
                self.error_log_file,
                maxBytes=5*1024*1024,   # 5MB
                backupCount=3,
                encoding='utf-8'
            )
            error_handler.setLevel(logging.ERROR)
            error_formatter = logging.Formatter(detailed_format)
            error_handler.setFormatter(error_formatter)
            logger.addHandler(error_handler)
        
        # 性能日志文件
        if performance_file:
            perf_handler = RotatingFileHandler(
                self.performance_log_file,
                maxBytes=5*1024*1024,   # 5MB
                backupCount=3,
                encoding='utf-8'
            )
            perf_handler.setLevel(logging.INFO)
            perf_formatter = logging.Formatter('%(asctime)s - %(message)s')
            perf_handler.setFormatter(perf_formatter)
            logger.addHandler(perf_handler)
        
        self.loggers[name] = logger
        return logger
    
    def setup_ui_logger(self) -> logging.Logger:
        """设置UI专用日志器"""
        return self.setup_logger(
            "UI",
            level=logging.INFO,
            console_output=False,
            file_output=True
        )
    
    def setup_ocr_logger(self) -> logging.Logger:
        """设置OCR专用日志器"""
        return self.setup_logger(
            "OCR",
            level=logging.DEBUG,
            console_output=True,
            file_output=True,
            error_file=True
        )
    
    def setup_api_logger(self) -> logging.Logger:
        """设置API专用日志器"""
        return self.setup_logger(
            "API",
            level=logging.INFO,
            console_output=False,
            file_output=True,
            error_file=True
        )
    
    def setup_performance_logger(self) -> logging.Logger:
        """设置性能专用日志器"""
        return self.setup_logger(
            "PERFORMANCE",
            level=logging.INFO,
            console_output=False,
            file_output=True,
            performance_file=True
        )
    
    def setup_cache_logger(self) -> logging.Logger:
        """设置缓存专用日志器"""
        return self.setup_logger(
            "CACHE",
            level=logging.DEBUG,
            console_output=False,
            file_output=True
        )
    
    def get_logger(self, name: str) -> logging.Logger:
        """获取日志器"""
        return self.loggers.get(name, self.setup_logger(name))
    
    def cleanup_old_logs(self, days: int = 30):
        """清理旧日志文件"""
        try:
            import time
            current_time = time.time()
            
            for log_file in self.log_dir.glob("*.log*"):
                if log_file.stat().st_mtime < current_time - (days * 24 * 60 * 60):
                    log_file.unlink()
                    print(f"删除旧日志文件: {log_file}")
        except Exception as e:
            print(f"清理日志文件失败: {e}")
    
    def get_log_stats(self) -> dict:
        """获取日志统计信息"""
        stats = {}
        try:
            for log_file in self.log_dir.glob("*.log"):
                if log_file.is_file():
                    size = log_file.stat().st_size
                    mtime = datetime.fromtimestamp(log_file.stat().st_mtime)
                    stats[log_file.name] = {
                        'size': size,
                        'size_mb': round(size / (1024 * 1024), 2),
                        'modified': mtime.strftime('%Y-%m-%d %H:%M:%S')
                    }
        except Exception as e:
            print(f"获取日志统计失败: {e}")
        
        return stats


# 全局日志设置实例
logger_setup = LoggerSetup()

# 便捷函数
def get_logger(name: str) -> logging.Logger:
    """获取日志器"""
    return logger_setup.get_logger(name)

def setup_main_logger() -> logging.Logger:
    """设置主日志器"""
    return logger_setup.setup_logger("StudyAssistant")

def setup_ui_logger() -> logging.Logger:
    """设置UI日志器"""
    return logger_setup.setup_ui_logger()

def setup_ocr_logger() -> logging.Logger:
    """设置OCR日志器"""
    return logger_setup.setup_ocr_logger()

def setup_api_logger() -> logging.Logger:
    """设置API日志器"""
    return logger_setup.setup_api_logger()

def setup_performance_logger() -> logging.Logger:
    """设置性能日志器"""
    return logger_setup.setup_performance_logger()

def setup_cache_logger() -> logging.Logger:
    """设置缓存日志器"""
    return logger_setup.setup_cache_logger()
