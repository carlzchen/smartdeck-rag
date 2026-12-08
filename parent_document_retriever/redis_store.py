"""
Redis 缓存模块（选做）：把 parent_document_t 的数据同步到 Redis，
查询时优先读 Redis（内存，更快），减少 MySQL 回表压力，未命中再回源 MySQL。
key = f"parent_document:{id}"，value = content
"""
import redis

from app.shared.runtime.logger import logger, step_log

from config import redis_config
from mysql_store import list_all_parent_documents

_KEY_PREFIX = "parent_document:"

_redis_client: redis.Redis | None = None


def get_redis_client() -> redis.Redis:
    """
    获取 Redis 客户端单例。
    :return: redis.Redis 实例
    """
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=redis_config.host,
            port=redis_config.port,
            db=redis_config.db,
            password=redis_config.password or None,
            decode_responses=True,
        )
        logger.info(f"Redis连接成功：{redis_config.host}:{redis_config.port}/{redis_config.db}")
    return _redis_client


def _build_key(parent_id: int) -> str:
    return f"{_KEY_PREFIX}{parent_id}"


def sync_parent_to_redis(parent_id: int, content: str) -> None:
    """
    单条同步：新写入一条父文档后立即同步进 Redis，保持两边数据一致。
    :param parent_id: parent_document_t.id
    :param content: 父文档内容
    """
    get_redis_client().set(_build_key(parent_id), content)


@step_log("sync_all_parents_to_redis")
def sync_all_parents_to_redis() -> int:
    """
    全量同步：把 MySQL parent_document_t 中现有数据一次性刷进 Redis。
    用于首次上线，或 Redis 数据丢失/重建后的补偿。
    :return: 本次同步的父文档条数
    """
    client = get_redis_client()
    parents = list_all_parent_documents()
    if not parents:
        return 0

    pipeline = client.pipeline()
    for parent_id, content in parents.items():
        pipeline.set(_build_key(parent_id), content)
    pipeline.execute()

    logger.info(f"Redis全量同步完成，共同步{len(parents)}条父文档")
    return len(parents)


def get_parent_content_from_redis(parent_id: int) -> str | None:
    """
    从 Redis 读取单条父文档内容，未命中返回 None（由调用方决定是否回源 MySQL）。
    :param parent_id: parent_document_t.id
    :return: 父文档内容或 None
    """
    return get_redis_client().get(_build_key(parent_id))


def get_parent_contents_from_redis(parent_ids: list[int]) -> dict[int, str]:
    """
    批量读取，使用 mget 一次网络往返拿到多条；未命中的 id 不会出现在返回字典里。
    :param parent_ids: parent_document_t.id 列表
    :return: {id: content} 字典，只包含命中的 id
    """
    if not parent_ids:
        return {}
    client = get_redis_client()
    values = client.mget([_build_key(pid) for pid in parent_ids])
    return {pid: value for pid, value in zip(parent_ids, values) if value is not None}
