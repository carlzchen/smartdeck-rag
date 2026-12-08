"""
MySQL 存储模块（必做）：负责 parent_document_t 表（父文档原文）的建表与读写。
表结构：parent_document_t(id BIGINT 自增主键, content LONGTEXT 父文档原文)
Milvus 子块集合里的 parent_id 就是这里的 id，检索到子块后靠它回表拿完整父文档。
"""
import pymysql
from pymysql.cursors import DictCursor

from app.shared.runtime.logger import logger, step_log

from config import mysql_config

TABLE_NAME = "parent_document_t"

_connection: pymysql.connections.Connection | None = None


def get_mysql_connection() -> pymysql.connections.Connection:
    """
    获取 MySQL 连接单例，连接断开时自动重连。
    :return: pymysql 连接对象
    """
    global _connection
    if _connection is None or not _connection.open:
        _connection = pymysql.connect(
            host=mysql_config.host,
            port=mysql_config.port,
            user=mysql_config.user,
            password=mysql_config.password,
            database=mysql_config.database,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=True,
        )
        logger.info(f"MySQL连接成功：{mysql_config.host}:{mysql_config.port}/{mysql_config.database}")
    return _connection


@step_log("ensure_parent_document_table")
def ensure_parent_document_table() -> None:
    """
    建表：parent_document_t(id, content)，已存在时不会重复创建。
    """
    conn = get_mysql_connection()
    with conn.cursor() as cursor:
        cursor.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                content LONGTEXT NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """
        )


@step_log("insert_parent_document")
def insert_parent_document(content: str) -> int:
    """
    插入一条父文档原文，返回自增主键 id（即 Milvus 子块要挂靠的 parent_id）。
    :param content: 父文档完整原文
    :return: 新插入记录的主键 id
    """
    conn = get_mysql_connection()
    with conn.cursor() as cursor:
        cursor.execute(f"INSERT INTO {TABLE_NAME} (content) VALUES (%s)", (content,))
        parent_id = cursor.lastrowid
    logger.info(f"父文档入库成功，parent_id={parent_id}")
    return parent_id


def get_parent_document(parent_id: int) -> str | None:
    """
    根据 id 查询父文档内容。
    :param parent_id: parent_document_t.id
    :return: 父文档内容；查不到返回 None
    """
    conn = get_mysql_connection()
    with conn.cursor() as cursor:
        cursor.execute(f"SELECT content FROM {TABLE_NAME} WHERE id = %s", (parent_id,))
        row = cursor.fetchone()
    return row["content"] if row else None


def get_parent_documents(parent_ids: list[int]) -> dict[int, str]:
    """
    批量查询父文档内容，返回 {id: content} 字典（不保证顺序，由调用方按需重新排序）。
    :param parent_ids: parent_document_t.id 列表
    :return: {id: content} 字典
    """
    if not parent_ids:
        return {}
    conn = get_mysql_connection()
    placeholders = ",".join(["%s"] * len(parent_ids))
    with conn.cursor() as cursor:
        cursor.execute(f"SELECT id, content FROM {TABLE_NAME} WHERE id IN ({placeholders})", parent_ids)
        rows = cursor.fetchall()
    return {row["id"]: row["content"] for row in rows}


def list_all_parent_documents() -> dict[int, str]:
    """
    读取全部父文档，供 Redis 全量同步使用。
    :return: {id: content} 字典
    """
    conn = get_mysql_connection()
    with conn.cursor() as cursor:
        cursor.execute(f"SELECT id, content FROM {TABLE_NAME}")
        rows = cursor.fetchall()
    return {row["id"]: row["content"] for row in rows}
