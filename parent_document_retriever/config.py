"""
父子文档检索(Parent Document Retriever)配置模块。
负责读取 MySQL / Redis / Milvus(子块集合) 相关的环境变量。
"""
from dataclasses import dataclass

from app.shared.config.common import env_str


def env_int(name: str, default: int = 0) -> int:
    """
    读取整数配置，变量不存在或格式非法时返回默认值。
    :param name: 环境变量名称
    :param default: 默认值
    :return: 转换后的整数
    """
    value = env_str(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass
class MySQLConfig:
    host: str
    port: int
    user: str
    password: str
    database: str


@dataclass
class RedisConfig:
    host: str
    port: int
    db: int
    password: str


@dataclass
class ParentChildMilvusConfig:
    collection_name: str


mysql_config = MySQLConfig(
    host=env_str("MYSQL_HOST", "127.0.0.1"),
    port=env_int("MYSQL_PORT", 3306),
    user=env_str("MYSQL_USER", "root"),
    password=env_str("MYSQL_PASSWORD", ""),
    database=env_str("MYSQL_DATABASE", "smartdeck"),
)

redis_config = RedisConfig(
    host=env_str("REDIS_HOST", "127.0.0.1"),
    port=env_int("REDIS_PORT", 6379),
    db=env_int("REDIS_DB", 0),
    password=env_str("REDIS_PASSWORD", ""),
)

parent_child_milvus_config = ParentChildMilvusConfig(
    collection_name=env_str("PARENT_CHILD_COLLECTION", "parent_child_chunks"),
)




