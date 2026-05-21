"""
自定义异常模块
"""
import logging
import traceback
from functools import wraps
from typing import Any, Callable, Optional, Type, Union


class StudyAssistantException(Exception):
    """答题助手基础异常类"""
    def __init__(self, message: str, error_code: str = None, details: dict = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code or "UNKNOWN_ERROR"
        self.details = details or {}
        self.timestamp = None
    
    def __str__(self):
        return f"[{self.error_code}] {self.message}"


class ConfigurationError(StudyAssistantException):
    """配置相关错误"""
    def __init__(self, message: str, config_key: str = None):
        super().__init__(message, "CONFIG_ERROR")
        self.config_key = config_key


class OCRError(StudyAssistantException):
    """OCR处理错误"""
    def __init__(self, message: str, image_info: dict = None):
        super().__init__(message, "OCR_ERROR")
        self.image_info = image_info or {}


class APIError(StudyAssistantException):
    """API调用错误"""
    def __init__(self, message: str, status_code: int = None, response_data: dict = None):
        super().__init__(message, "API_ERROR")
        self.status_code = status_code
        self.response_data = response_data or {}


class CacheError(StudyAssistantException):
    """缓存操作错误"""
    def __init__(self, message: str, cache_key: str = None):
        super().__init__(message, "CACHE_ERROR")
        self.cache_key = cache_key


class QuestionBankError(StudyAssistantException):
    """题库操作错误"""
    def __init__(self, message: str, file_path: str = None):
        super().__init__(message, "QUESTION_BANK_ERROR")
        self.file_path = file_path


class ValidationError(StudyAssistantException):
    """数据验证错误"""
    def __init__(self, message: str, field_name: str = None, field_value: Any = None):
        super().__init__(message, "VALIDATION_ERROR")
        self.field_name = field_name
        self.field_value = field_value


class ErrorHandler:
    """错误处理器"""
    
    def __init__(self, logger: logging.Logger = None):
        self.logger = logger or logging.getLogger(__name__)
        self.error_callbacks = {}
    
    def register_callback(self, error_type: Type[Exception], callback: Callable):
        """注册错误回调"""
        self.error_callbacks[error_type] = callback
    
    def handle_error(self, error: Exception, context: dict = None):
        """处理错误"""
        context = context or {}
        
        # 记录错误日志
        self.logger.error(f"发生错误: {error}", exc_info=True)
        if context:
            self.logger.error(f"错误上下文: {context}")
        
        # 调用注册的回调
        for error_type, callback in self.error_callbacks.items():
            if isinstance(error, error_type):
                try:
                    callback(error, context)
                except Exception as callback_error:
                    self.logger.error(f"错误回调执行失败: {callback_error}")
    
    def safe_execute(self, default: Any = None, 
                    error_types: Union[Type[Exception], tuple] = None,
                    callback: Callable = None):
        """安全执行装饰器"""
        def decorator(func: Callable):
            @wraps(func)
            def wrapper(*args, **kwargs):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    # 检查是否为指定的错误类型
                    if error_types and not isinstance(e, error_types):
                        raise
                    
                    # 处理错误
                    context = {
                        'function': func.__name__,
                        'args': str(args)[:200],  # 限制长度
                        'kwargs': str(kwargs)[:200]
                    }
                    self.handle_error(e, context)
                    
                    # 执行自定义回调
                    if callback:
                        try:
                            return callback(e, *args, **kwargs)
                        except Exception as callback_error:
                            self.logger.error(f"自定义回调执行失败: {callback_error}")
                    
                    return default
            return wrapper
        return decorator


# 全局错误处理器实例
global_error_handler = ErrorHandler()


def safe_execute(default: Any = None, 
                error_types: Union[Type[Exception], tuple] = None,
                callback: Callable = None):
    """全局安全执行装饰器"""
    return global_error_handler.safe_execute(default, error_types, callback)


def handle_error(error: Exception, context: dict = None):
    """全局错误处理函数"""
    global_error_handler.handle_error(error, context)


def register_error_callback(error_type: Type[Exception], callback: Callable):
    """注册全局错误回调"""
    global_error_handler.register_callback(error_type, callback)
