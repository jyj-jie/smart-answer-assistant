"""
安全配置管理模块
"""
import base64
import hashlib
import json
import os
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from typing import Dict, Any, Optional
from logger_setup import get_logger
from exceptions import ConfigurationError, safe_execute

logger = get_logger(__name__)


class SecureConfigManager:
    """安全配置管理器"""
    
    def __init__(self, config_path: str = None):
        self.config_path = config_path or os.path.join(
            os.path.dirname(__file__), "app_config.json"
        )
        self.encrypted_config_path = self.config_path.replace('.json', '_encrypted.json')
        self.key_path = os.path.join(
            os.path.dirname(__file__), ".config_key"
        )
        
        self._fernet = None
        self._config = {}
        self._load_or_create_key()
        self.load_config()
    
    def _load_or_create_key(self):
        """加载或创建加密密钥"""
        try:
            if os.path.exists(self.key_path):
                # 加载现有密钥
                with open(self.key_path, 'rb') as f:
                    key = f.read()
            else:
                # 创建新密钥
                key = Fernet.generate_key()
                with open(self.key_path, 'wb') as f:
                    f.write(key)
                # 设置文件权限（仅当前用户可读写）
                os.chmod(self.key_path, 0o600)
            
            self._fernet = Fernet(key)
            logger.debug("加密密钥已加载")
            
        except Exception as e:
            logger.error(f"密钥加载失败: {e}")
            raise ConfigurationError(f"加密密钥初始化失败: {e}")
    
    def _encrypt_data(self, data: str) -> str:
        """加密数据"""
        try:
            if not self._fernet:
                raise ConfigurationError("加密器未初始化")
            
            encrypted_bytes = self._fernet.encrypt(data.encode('utf-8'))
            return base64.b64encode(encrypted_bytes).decode('utf-8')
        except Exception as e:
            logger.error(f"数据加密失败: {e}")
            raise ConfigurationError(f"数据加密失败: {e}")
    
    def _decrypt_data(self, encrypted_data: str) -> str:
        """解密数据"""
        try:
            if not self._fernet:
                raise ConfigurationError("加密器未初始化")
            
            encrypted_bytes = base64.b64decode(encrypted_data.encode('utf-8'))
            decrypted_bytes = self._fernet.decrypt(encrypted_bytes)
            return decrypted_bytes.decode('utf-8')
        except Exception as e:
            logger.error(f"数据解密失败: {e}")
            raise ConfigurationError(f"数据解密失败: {e}")
    
    def _get_sensitive_fields(self) -> set:
        """获取需要加密的敏感字段"""
        return {
            'api_key',
            'api_secret',
            'password',
            'token',
            'private_key',
            'database_password',
            'encryption_key'
        }
    
    def _encrypt_sensitive_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """加密配置中的敏感字段"""
        sensitive_fields = self._get_sensitive_fields()
        encrypted_config = config.copy()
        
        for field in sensitive_fields:
            if field in config and config[field]:
                try:
                    encrypted_config[field] = self._encrypt_data(str(config[field]))
                    logger.debug(f"字段 {field} 已加密")
                except Exception as e:
                    logger.warning(f"字段 {field} 加密失败: {e}")
        
        return encrypted_config
    
    def _decrypt_sensitive_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """解密配置中的敏感字段"""
        sensitive_fields = self._get_sensitive_fields()
        decrypted_config = config.copy()
        
        for field in sensitive_fields:
            if field in config and config[field]:
                try:
                    # 尝试解密
                    decrypted_value = self._decrypt_data(str(config[field]))
                    decrypted_config[field] = decrypted_value
                    logger.debug(f"字段 {field} 已解密")
                except Exception as e:
                    # 如果解密失败，可能是未加密的旧配置
                    logger.debug(f"字段 {field} 解密失败，保持原值: {e}")
                    # 保持原值不变
        
        return decrypted_config
    
    @safe_execute(default={})
    def load_config(self) -> Dict[str, Any]:
        """加载配置文件"""
        # 优先尝试加载加密配置
        if os.path.exists(self.encrypted_config_path):
            try:
                with open(self.encrypted_config_path, 'r', encoding='utf-8') as f:
                    encrypted_data = json.load(f)
                
                # 解密敏感字段
                self._config = self._decrypt_sensitive_config(encrypted_data)
                logger.info("已加载加密配置文件")
                return self._config
                
            except Exception as e:
                logger.error(f"加载加密配置失败: {e}")
        
        # 回退到普通配置文件
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                if isinstance(data, dict):
                    self._config = data
                    logger.info("已加载普通配置文件")
                    
                    # 自动迁移到加密配置
                    self.save_config()
                    return self._config
                    
            except Exception as e:
                logger.error(f"加载配置文件失败: {e}")
        
        # 默认配置
        self._config = {}
        logger.info("使用默认配置")
        return self._config
    
    @safe_execute(default=None)
    def save_config(self):
        """保存配置文件"""
        try:
            # 加密敏感字段
            encrypted_config = self._encrypt_sensitive_config(self._config)
            
            # 保存加密配置
            with open(self.encrypted_config_path, 'w', encoding='utf-8') as f:
                json.dump(encrypted_config, f, ensure_ascii=False, indent=2)
            
            # 删除普通配置文件（如果存在）
            if os.path.exists(self.config_path):
                os.remove(self.config_path)
            
            logger.info("配置已安全保存")
            
        except Exception as e:
            logger.error(f"保存配置失败: {e}")
            raise ConfigurationError(f"保存配置失败: {e}")
    
    def get(self, key: str, default: Any = None) -> Any:
        """获取配置值"""
        return self._config.get(key, default)
    
    def set(self, key: str, value: Any):
        """设置配置值"""
        self._config[key] = value
    
    def update(self, data: Dict[str, Any]):
        """批量更新配置"""
        self._config.update(data)
    
    def delete(self, key: str):
        """删除配置项"""
        if key in self._config:
            del self._config[key]
    
    def set_sensitive(self, key: str, value: str):
        """设置敏感配置值（自动加密）"""
        if key in self._get_sensitive_fields():
            # 敏感字段会在保存时自动加密
            self._config[key] = value
            logger.debug(f"敏感字段 {key} 已设置")
        else:
            self._config[key] = value
    
    def get_sensitive(self, key: str, default: Any = None) -> Any:
        """获取敏感配置值（自动解密）"""
        value = self._config.get(key, default)
        if key in self._get_sensitive_fields() and value:
            try:
                # 如果是加密值，进行解密
                return self._decrypt_data(str(value))
            except:
                # 如果解密失败，返回原值
                return value
        return value
    
    def validate_config(self) -> Dict[str, str]:
        """验证配置完整性"""
        errors = {}
        
        # 验证必需的API配置
        if not self.get('api_key'):
            errors['api_key'] = 'API密钥未配置'
        
        if not self.get('base_url'):
            errors['base_url'] = 'API基础URL未配置'
        
        if not self.get('model'):
            errors['model'] = '模型名称未配置'
        
        # 验证URL格式
        base_url = self.get('base_url')
        if base_url and not base_url.startswith(('http://', 'https://')):
            errors['base_url'] = 'API基础URL格式无效'
        
        # 验证Tesseract路径
        tess_path = self.get('tesseract_cmd')
        if tess_path and not os.path.exists(tess_path):
            errors['tesseract_cmd'] = 'Tesseract路径不存在'
        
        return errors
    
    def export_config(self, export_path: str, include_sensitive: bool = False):
        """导出配置（可选择是否包含敏感信息）"""
        try:
            export_config = self._config.copy()
            
            if not include_sensitive:
                # 移除敏感字段
                for field in self._get_sensitive_fields():
                    export_config.pop(field, None)
            
            with open(export_path, 'w', encoding='utf-8') as f:
                json.dump(export_config, f, ensure_ascii=False, indent=2)
            
            logger.info(f"配置已导出到: {export_path}")
            
        except Exception as e:
            logger.error(f"导出配置失败: {e}")
            raise ConfigurationError(f"导出配置失败: {e}")
    
    def import_config(self, import_path: str, merge: bool = True):
        """导入配置"""
        try:
            with open(import_path, 'r', encoding='utf-8') as f:
                imported_config = json.load(f)
            
            if merge:
                self._config.update(imported_config)
            else:
                self._config = imported_config
            
            # 保存更新后的配置
            self.save_config()
            logger.info(f"配置已从 {import_path} 导入")
            
        except Exception as e:
            logger.error(f"导入配置失败: {e}")
            raise ConfigurationError(f"导入配置失败: {e}")
    
    def get_config_info(self) -> Dict[str, Any]:
        """获取配置信息"""
        return {
            'config_path': self.config_path,
            'encrypted_config_path': self.encrypted_config_path,
            'key_exists': os.path.exists(self.key_path),
            'encrypted_config_exists': os.path.exists(self.encrypted_config_path),
            'config_keys': list(self._config.keys()),
            'sensitive_fields_count': len(
                [k for k in self._config.keys() 
                 if k in self._get_sensitive_fields()]
            )
        }
    
    @property
    def config(self) -> Dict[str, Any]:
        """获取完整配置（已解密）"""
        return self._config.copy()
