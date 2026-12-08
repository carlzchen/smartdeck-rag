"""
工具脚本，用于处理 download reranker 相关的辅助任务。

将 BAAI/bge-reranker-v2-m3 下载到本地共享模型目录 ~/models/bge-reranker-v2-m3
（约定见 ~/models/README.md），与 .env 中的 BGE_RERANKER_LARGE 保持一致。
可用环境变量 MODELS_DIR 覆盖根目录。
"""
import os

from modelscope import snapshot_download

models_dir = os.path.expanduser(os.environ.get("MODELS_DIR", "~/models"))
local_dir = os.path.join(models_dir, "bge-reranker-v2-m3")

model_dir = snapshot_download("BAAI/bge-reranker-v2-m3", local_dir=local_dir)
print("下载完成，模型目录：", model_dir)
