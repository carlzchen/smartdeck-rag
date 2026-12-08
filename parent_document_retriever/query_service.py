"""
查询服务：
1. 在 Milvus 子块集合做混合检索，命中子块
2. 从命中子块里取出 parent_id（去重，保持相关性排序）
3. 必做：拿 parent_id 去 MySQL parent_document_t 查完整父文档内容
   选做：优先查 Redis（更快），未命中再回源 MySQL 并回填 Redis
4. 把父文档内容作为上下文交给大模型，生成最终回答
"""
from langchain_core.messages import HumanMessage, SystemMessage

from app.infra.llm.providers import llm_providers
from app.shared.model.embedding_utils import generate_embeddings
from app.shared.runtime.logger import logger, step_log

from milvus_child_store import search_child_chunks
from mysql_store import get_parent_documents
from redis_store import get_parent_contents_from_redis, sync_parent_to_redis

_SYSTEM_PROMPT = "你是知识库问答助手，请只根据下面提供的资料回答用户问题，资料中没有的内容不要编造。"


def _embed_query(query: str) -> tuple[list[float], dict[int, float]]:
    """把用户问题编码成 dense/sparse 向量，用于子块混合检索。"""
    result = generate_embeddings([query])
    return result["dense"][0], result["sparse"][0]


def _dedup_parent_ids(hits: list[dict]) -> list[int]:
    """子块按相关性排序后去重 parent_id，保留第一次出现的顺序（即相关性顺序）。"""
    seen = set()
    ordered_ids = []
    for hit in hits:
        parent_id = hit.get("parent_id")
        if parent_id is not None and parent_id not in seen:
            seen.add(parent_id)
            ordered_ids.append(parent_id)
    return ordered_ids


@step_log("retrieve_parent_contents_via_mysql")
def retrieve_parent_contents_via_mysql(query: str, top_k: int = 5) -> list[str]:
    """
    必做链路：Milvus子块检索 -> parent_id -> MySQL回表拿父文档原文。
    :param query: 用户问题
    :param top_k: 子块检索返回条数
    :return: 按相关性排序的父文档内容列表
    """
    dense_vector, sparse_vector = _embed_query(query)
    hits = search_child_chunks(dense_vector, sparse_vector, limit=top_k)
    parent_ids = _dedup_parent_ids(hits)

    parent_map = get_parent_documents(parent_ids)
    # 按相关性顺序返回；缺失的id说明MySQL中数据已被删除，直接跳过
    return [parent_map[pid] for pid in parent_ids if pid in parent_map]


@step_log("retrieve_parent_contents_via_redis")
def retrieve_parent_contents_via_redis(query: str, top_k: int = 5) -> list[str]:
    """
    选做链路：Milvus子块检索 -> parent_id -> 优先查Redis，未命中再回源MySQL并回填Redis。
    :param query: 用户问题
    :param top_k: 子块检索返回条数
    :return: 按相关性排序的父文档内容列表
    """
    dense_vector, sparse_vector = _embed_query(query)
    hits = search_child_chunks(dense_vector, sparse_vector, limit=top_k)
    parent_ids = _dedup_parent_ids(hits)

    redis_map = get_parent_contents_from_redis(parent_ids)
    missing_ids = [pid for pid in parent_ids if pid not in redis_map]

    if missing_ids:
        logger.info(f"Redis未命中parent_id={missing_ids}，回源MySQL并回填Redis")
        mysql_map = get_parent_documents(missing_ids)
        for pid, content in mysql_map.items():
            sync_parent_to_redis(pid, content)
        redis_map.update(mysql_map)

    return [redis_map[pid] for pid in parent_ids if pid in redis_map]


def answer_with_llm(query: str, parent_contents: list[str]) -> str:
    """
    把父文档内容作为上下文，交给大模型生成最终回答。
    :param query: 用户问题
    :param parent_contents: 命中的父文档内容列表
    :return: 大模型回答文本
    """
    if not parent_contents:
        return "抱歉，没有检索到相关资料，无法回答该问题。"

    context = "\n\n---\n\n".join(parent_contents)
    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=f"资料：\n{context}\n\n问题：{query}"),
    ]
    response = llm_providers.chat().invoke(messages)
    return response.content
