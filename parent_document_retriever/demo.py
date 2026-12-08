"""
本地联调脚本：跑通 父文档入库 -> 查询(MySQL链路 / Redis链路) 的完整流程。
父文档取自 output/hak180产品安全手册/test.md。
运行前提：MySQL / Redis / Milvus 均已可连接（参考项目根 docker-compose.yml，
可执行 `docker compose up -d mysql redis milvus etcd minio` 启动依赖）。
"""
import os

from app.shared.runtime.logger import logger
from app.shared.utils.path_util import PROJECT_ROOT

from ingest_service import ingest_parent_document
from query_service import answer_with_llm, retrieve_parent_contents_via_mysql, retrieve_parent_contents_via_redis
from redis_store import sync_all_parents_to_redis

TEST_MD_PATH = os.path.join(PROJECT_ROOT, "output", "hak180产品安全手册", "test.md")

if __name__ == "__main__":
    if not os.path.exists(TEST_MD_PATH):
        logger.error(f"测试文件不存在：{TEST_MD_PATH}")
        raise FileNotFoundError(TEST_MD_PATH)

    with open(TEST_MD_PATH, "r", encoding="utf-8") as f:
        sample_parent_content = f.read()

    parent_id = ingest_parent_document(sample_parent_content, sync_to_redis=True)
    logger.info(f"测试父文档入库完成，parent_id={parent_id}")

    # 选做：把已有数据全量同步一次，模拟“老数据补同步”场景
    sync_all_parents_to_redis()

    query = "长沙市有哪些区？"

    logger.info("=== 必做链路：MySQL回表 ===")
    mysql_contents = retrieve_parent_contents_via_mysql(query)
    logger.info(f"命中父文档数：{len(mysql_contents)}")
    logger.info(f"大模型回答：{answer_with_llm(query, mysql_contents)}")

    logger.info("=== 选做链路：Redis优先 ===")
    redis_contents = retrieve_parent_contents_via_redis(query)
    logger.info(f"命中父文档数：{len(redis_contents)}")
    logger.info(f"大模型回答：{answer_with_llm(query, redis_contents)}")
