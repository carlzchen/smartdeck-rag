# Smartdeck · 产品手册 RAG 问答系统

面向工业产品手册（说明书、安全手册等 PDF）的检索增强问答系统：文档经版面解析与图片理解后入库，查询时通过主体确认、多路召回、融合重排生成带出处的答案，并以 SSE 流式返回。

## 架构

两条 LangGraph 流水线，分别对外提供导入服务与查询服务（FastAPI）：

```
导入：上传 PDF → MinerU 版面解析（PDF → Markdown）→ 图片转存 MinIO 并由视觉模型生成描述
      → 按标题层级精细切分 → 识别文档主体（产品名）→ BGE-M3 稠密 + 稀疏向量 → Milvus

查询：问题 → 主体（产品名）确认 → 向量检索 ∥ HyDE 检索 ∥ 联网搜索（MCP）
      → RRF 融合 → bge-reranker 重排 → 大模型生成答案（SSE 流式）→ 会话历史写入 MongoDB
```

## 设计要点

- **主体确认**：先识别问题对应的产品，再在该产品范围内检索，避免多款产品手册内容串扰。
- **多路召回**：稠密与稀疏混合检索、HyDE 假设文档检索、联网搜索三路并行，RRF 融合后交叉编码重排。
- **多模态**：手册插图经视觉模型生成文字描述后参与检索，回答可附原图。
- **评测模块**：`app/rag_eval` 提供数据集构建、批量评测与指标计算（命中率、召回、排序指标），可整体迁移到同构项目。
- **父子文档检索**（`parent_document_retriever/`）：Milvus 存储细粒度子块保证召回精度，MySQL 存储完整父文档、Redis 作缓存，保证送入大模型的上下文完整。

## 运行

```bash
docker compose up -d                 # Milvus、etcd、MinIO（自动建桶）、MongoDB
uv sync
# .env 中配置：OPENAI_BASE_URL / OPENAI_API_KEY（兼容接口，如 DashScope）、MINERU_BASE_URL / MINERU_API_TOKEN，
#             MILVUS_URL、MONGO_URL、MINIO_ENDPOINT
uv run python -m app.api.http.import_server   # 导入服务 :8000（/import/html）
uv run python -m app.api.http.query_server    # 查询服务 :8001（/html）
```

## 技术栈

LangGraph · MinerU · Qwen-VL · BGE-M3 · bge-reranker-v2-m3 · Milvus · MongoDB · MinIO · MCP · FastAPI · SSE · Docker Compose
