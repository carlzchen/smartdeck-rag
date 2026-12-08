"""
工具模块，负责提供 reranker 相关的辅助能力。
"""
import os

from FlagEmbedding import FlagReranker

from app.shared.config.reranker_config import reranker_config
from app.shared.runtime.logger import logger

_DEFAULT_RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
_reranker_model: FlagReranker | None = None


def get_reranker_model() -> FlagReranker:
    """
    获取重排模型单例对象。

    Returns:
        FlagReranker: 初始化完成的重排模型实例。
    """
    global _reranker_model
    if _reranker_model is None:
        # 优先用本地路径（BGE_RERANKER_LARGE）；不存在时回退到仓库名联网自动下载
        local_path = reranker_config.bge_reranker_large
        if local_path and os.path.exists(local_path):
            model_name_or_path = local_path
        else:
            if local_path:
                logger.warning(f"重排模型本地路径不存在，回退到仓库名自动下载：{local_path}")
            model_name_or_path = _DEFAULT_RERANKER_MODEL
        logger.info(f"开始初始化重排模型：{model_name_or_path}")
        _reranker_model = FlagReranker(
            model_name_or_path=model_name_or_path,
            device=reranker_config.bge_reranker_device,
            use_fp16=reranker_config.bge_reranker_fp16,
        )
        logger.success("重排模型初始化成功")
    return _reranker_model
