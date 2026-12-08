# Parent Document Retriever 总结

父子文档检索：Milvus 只存**切碎的小子块**（检索精准），MySQL 存**完整父文档**（喂给大模型上下文完整）；子块通过 `parent_id` 关联父文档，Redis 是可选的加速缓存。

## 一、整体架构

```mermaid
flowchart LR
    subgraph 入库
        A[父文档原文<br/>test.md] --> B[MySQL<br/>parent_document_t]
        B -->|拿到自增id=parent_id| C[切分子块]
        C --> D[生成 dense/sparse 向量]
        D --> E[Milvus<br/>parent_child_chunks<br/>parent_id + 向量]
        B -.选做同步.-> F[Redis<br/>key=parent_id]
    end

    subgraph 查询
        Q[用户问题] --> QE[生成 query 向量]
        QE --> S[Milvus 混合检索子块]
        S --> P[取出命中子块的 parent_id 并去重]
        P -->|必做| M[MySQL 按 id 查父文档]
        P -.选做,优先.-> R[Redis 按 id 查父文档]
        R -.未命中回源.-> M
        M --> L[大模型 + 父文档内容]
        R --> L
        L --> ANS[最终回答]
    end
```

**核心设计**：检索的最小单位（子块）和喂给大模型的最小单位（父文档）是分开的——子块小，检索定位准；父文档完整，大模型看到的上下文不会因为切块被切碎。

## 二、每个文件的作用

| 文件 | 角色 | 一句话职责 |
|---|---|---|
| `config.py` | 配置 | 读取 MySQL / Redis / Milvus 集合名相关的环境变量（`.env`） |
| `mysql_store.py` | 存储层（必做） | `parent_document_t` 表的建表、插入、按 id/批量查询父文档原文 |
| `milvus_child_store.py` | 存储层（必做） | 子块集合的建表(schema：`parent_id`+`content`+`dense_vector`+`sparse_vector`)、批量写入、混合检索 |
| `redis_store.py` | 存储层（选做） | 把 `parent_document_t` 同步进 Redis（单条/全量/批量读），查询时优先读它更快 |
| `ingest_service.py` | 业务流程（入库） | 编排"父文档存MySQL → 切子块 → 生成向量 → 子块存Milvus → (可选)同步Redis" |
| `query_service.py` | 业务流程（查询） | 编排"子块检索 → 取parent_id → 回表(MySQL/Redis) → 交给大模型回答" |
| `demo.py` | 联调入口 | 读取 `output/hak180产品安全手册/test.md` 跑一遍完整入库+两条查询链路，验证效果 |
| `__init__.py` | 占位 | 空文件，仅保留目录可作为包的可能性 |

## 三、入库流程详解（`ingest_service.py::ingest_parent_document`）

```mermaid
sequenceDiagram
    participant Demo as demo.py
    participant Ingest as ingest_service
    participant MySQL as mysql_store
    participant Redis as redis_store
    participant Emb as embedding_utils
    participant Milvus as milvus_child_store

    Demo->>Ingest: ingest_parent_document(父文档原文)
    Ingest->>MySQL: ensure_parent_document_table()
    Ingest->>MySQL: insert_parent_document(content)
    MySQL-->>Ingest: parent_id
    opt sync_to_redis=True
        Ingest->>Redis: sync_parent_to_redis(parent_id, content)
    end
    Ingest->>Ingest: split_into_child_chunks(content)
    Ingest->>Emb: generate_embeddings(子块列表)
    Emb-->>Ingest: dense_vector[] + sparse_vector[]
    Ingest->>Milvus: prepare_parent_child_collection()
    Ingest->>Milvus: insert_child_chunks([{parent_id,content,dense,sparse}...])
    Ingest-->>Demo: parent_id
```

## 四、查询流程详解（`query_service.py`）

```mermaid
sequenceDiagram
    participant Demo as demo.py
    participant Query as query_service
    participant Emb as embedding_utils
    participant Milvus as milvus_child_store
    participant MySQL as mysql_store
    participant Redis as redis_store
    participant LLM as llm_providers

    Demo->>Query: retrieve_parent_contents_via_mysql(问题)
    Query->>Emb: 生成问题向量
    Query->>Milvus: search_child_chunks(dense,sparse)
    Milvus-->>Query: 命中子块[parent_id, content, distance]
    Query->>Query: 按相关性去重 parent_id
    Query->>MySQL: get_parent_documents(parent_ids)
    MySQL-->>Query: {id: 父文档内容}
    Query-->>Demo: 父文档内容列表

    Note over Query,Redis: 选做链路 retrieve_parent_contents_via_redis 多一步
    Query->>Redis: get_parent_contents_from_redis(parent_ids)
    Redis-->>Query: 命中的部分
    alt 有未命中的id
        Query->>MySQL: get_parent_documents(missing_ids)
        MySQL-->>Query: 补齐内容
        Query->>Redis: sync_parent_to_redis(回填)
    end

    Demo->>LLM: answer_with_llm(问题, 父文档内容列表)
    LLM-->>Demo: 最终回答
```

## 五、模块依赖关系

```mermaid
flowchart TD
    demo[demo.py] --> ingest[ingest_service.py]
    demo --> query[query_service.py]
    demo --> redis_store[redis_store.py]

    ingest --> mysql_store[mysql_store.py]
    ingest --> milvus_child_store[milvus_child_store.py]
    ingest --> redis_store

    query --> milvus_child_store
    query --> mysql_store
    query --> redis_store

    mysql_store --> config[config.py]
    milvus_child_store --> config
    redis_store --> config
    redis_store --> mysql_store

    mysql_store -.复用.-> pymysql[(pymysql)]
    milvus_child_store -.复用.-> app_clients[app.shared.clients<br/>milvus_utils]
    redis_store -.复用.-> redis_sdk[(redis)]
    ingest -.复用.-> app_embed[app.shared.model<br/>embedding_utils]
    query -.复用.-> app_embed
    query -.复用.-> app_llm[app.infra.llm<br/>providers]
```

`config.py` 是最底层，被 `mysql_store` / `milvus_child_store` / `redis_store` 三个存储层共用；`ingest_service` 和 `query_service` 是业务编排层，调用存储层 + 复用主项目已有的 embedding / LLM 能力；`demo.py` 是最上层的联调入口。

## 六、必做 / 选做对照

| 需求 | 对应实现 |
|---|---|
| 必做-建 MySQL 表 `parent_document_t(id, content)` | `mysql_store.py::ensure_parent_document_table` |
| 必做-建 Milvus 子块集合(含 parent_id + 稀疏/稠密向量) | `milvus_child_store.py::prepare_parent_child_collection` |
| 必做-查询：子块→parent_id→MySQL→喂大模型 | `query_service.py::retrieve_parent_contents_via_mysql` + `answer_with_llm` |
| 选做-同步 `parent_document_t` 到 Redis(key=id,value=content) | `redis_store.py::sync_parent_to_redis` / `sync_all_parents_to_redis` |
| 选做-查询优先走 Redis，效率更高 | `query_service.py::retrieve_parent_contents_via_redis` |

## 七、依赖的外部环境

- MySQL、Redis、Milvus 均由项目根目录的 `docker-compose.yml` 提供本地实例。
- 本机因端口占用（另一项目 `tcm-*` 已占用默认的 3306/6379），实际映射为 **MySQL:3307**、**Redis:6380**，见 `.env` 中的 `MYSQL_PORT` / `REDIS_PORT`。
- Milvus 地址、向量模型(BGE-M3)、大模型(qwen-plus)均复用主项目 `app/shared` / `app/infra` 下已有的配置和客户端，没有重复造轮子。
