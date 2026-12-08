"""
Milvus 子块存储模块（必做）：负责子块集合的建表(schema)、写入与混合检索。
子块集合核心字段：parent_id(关联 MySQL parent_document_t.id) + dense_vector + sparse_vector。
检索时用子块向量做混合搜索，命中后靠 parent_id 回表拿父文档完整原文。
"""
from typing import Any

from pymilvus import DataType

from app.shared.clients import create_hybrid_search_requests, get_milvus_client, hybrid_search
from app.shared.runtime.logger import logger, step_log

from config import parent_child_milvus_config

COLLECTION_NAME = parent_child_milvus_config.collection_name


@step_log("prepare_parent_child_collection")
def prepare_parent_child_collection() -> None:
    """
    准备子块集合：不存在时创建 schema + 索引，已存在直接返回。
    """
    client = get_milvus_client()
    if client.has_collection(collection_name=COLLECTION_NAME):
        return

    schema = client.create_schema(auto_id=True, enable_dynamic_field=True)
    schema.add_field(field_name="chunk_id", datatype=DataType.INT64, is_primary=True, auto_id=True)
    # 关联 MySQL parent_document_t 主键，检索到子块后靠它回表拿父文档原文
    schema.add_field(field_name="parent_id", datatype=DataType.INT64)
    schema.add_field(field_name="content", datatype=DataType.VARCHAR, max_length=65535)
    schema.add_field(field_name="dense_vector", datatype=DataType.FLOAT_VECTOR, dim=1024)
    schema.add_field(field_name="sparse_vector", datatype=DataType.SPARSE_FLOAT_VECTOR)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="dense_vector",
        index_type="HNSW",
        index_name="dense_vector_index",
        metric_type="COSINE",
        params={"M": 64, "efConstruction": 100},
    )
    index_params.add_index(
        field_name="sparse_vector",
        index_type="SPARSE_INVERTED_INDEX",
        index_name="sparse_vector_index",
        metric_type="IP",
        params={"inverted_index_algo": "DAAT_MAXSCORE"},
    )
    client.create_collection(collection_name=COLLECTION_NAME, schema=schema, index_params=index_params)
    logger.info(f"子块集合[{COLLECTION_NAME}]创建完成")


@step_log("insert_child_chunks")
def insert_child_chunks(child_chunks: list[dict[str, Any]]) -> None:
    """
    批量写入子块，每条数据需包含 parent_id / content / dense_vector / sparse_vector。
    :param child_chunks: 子块数据列表
    """
    client = get_milvus_client()
    result = client.insert(collection_name=COLLECTION_NAME, data=child_chunks)
    logger.info(f"子块入库成功，总条数：{result.get('insert_count', 0)}")


def search_child_chunks(
    dense_vector: list[float],
    sparse_vector: dict[int, float],
    limit: int = 5,
) -> list[dict[str, Any]]:
    """
    子块混合检索：返回命中的子块列表（含 parent_id / content / distance），按相关性降序排列。
    :param dense_vector: 查询文本的稠密向量
    :param sparse_vector: 查询文本的稀疏向量
    :param limit: 返回条数
    :return: 命中子块列表
    """
    client = get_milvus_client()
    reqs = create_hybrid_search_requests(dense_vector=dense_vector, sparse_vector=sparse_vector, limit=limit)
    res = hybrid_search(
        client=client,
        collection_name=COLLECTION_NAME,
        reqs=reqs,
        limit=limit,
        output_fields=["parent_id", "content"],
    )
    if not res:
        return []

    hits = []
    for hit in res[0]:
        entity = hit.get("entity", {})
        hits.append({
            "chunk_id": hit.get("id"),
            "parent_id": entity.get("parent_id"),
            "content": entity.get("content"),
            "distance": hit.get("distance"),
        })
    return hits
