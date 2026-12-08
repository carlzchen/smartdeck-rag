"""
工具脚本，用于处理 download bgem3 相关的辅助任务。

将 BAAI/bge-m3 下载到本地共享模型目录 ~/models/bge-m3
（约定见 ~/models/README.md），与 .env 中的 BGE_M3_PATH 保持一致。
可用环境变量 MODELS_DIR 覆盖根目录。
"""
import os

from modelscope import snapshot_download

models_dir = os.path.expanduser(os.environ.get("MODELS_DIR", "~/models"))
local_dir = os.path.join(models_dir, "bge-m3")

model_dir = snapshot_download("BAAI/bge-m3", local_dir=local_dir)
print(f"模型已下载到: {model_dir}")
