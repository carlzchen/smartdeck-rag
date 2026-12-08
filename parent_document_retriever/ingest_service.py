"""
入库服务（必做 + 选做）：
父文档整篇存 MySQL，切分出的子块(向量化后)存 Milvus，父子通过 parent_id 关联；
可选把父文档同步一份到 Redis，供查询时优先读取。
"""
# MarkdownHeaderTextSplitter：按 #/##/### 这种markdown标题切分
# RecursiveCharacterTextSplitter：按固定长度切分（当某个标题下内容太长时兜底用）
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

# 复用主项目已经写好的“文本转向量”能力，不用自己重新实现BGE-M3调用
from app.shared.model.embedding_utils import generate_embeddings
# logger：打印日志；step_log：装饰器，自动打印“步骤开始/完成/异常”，不用每个函数手写
from app.shared.runtime.logger import logger, step_log

# 下面这三个都是本目录下的兄弟模块（同目录裸名导入，见README里的说明）
# insert_child_chunks：把子块批量写进Milvus；prepare_parent_child_collection：建Milvus集合(表)
from milvus_child_store import insert_child_chunks, prepare_parent_child_collection
# ensure_parent_document_table：建MySQL表；insert_parent_document：插入一条父文档，返回自增id
from mysql_store import ensure_parent_document_table, insert_parent_document
# sync_parent_to_redis：把一条父文档同步写进Redis(选做功能)
from redis_store import sync_parent_to_redis

# 子块切分参数：按标题切完后，如果某一段内容还是超过这个长度(字符数)，才会再做一次定长兜底切分
CHILD_CHUNK_SIZE = 300
# 定长切分时，相邻两个子块之间重叠30个字符，避免句子被硬生生切断、丢失语义
CHILD_CHUNK_OVERLAP = 30

# 生成markdown标题层级配置：[("#","h1"), ("##","h2"), ("###","h3") ... ("######","h6")]
# f"{'#'*level}" 表示 level个"#"连在一起；f"h{level}" 是给这一级标题起的标签名(h1~h6)
# MarkdownHeaderTextSplitter 需要这种 [(标题符号, 标签名), ...] 格式的列表作为切分依据
_MARKDOWN_HEADERS = [(f"{'#' * level}", f"h{level}") for level in range(1, 7)]


def split_into_child_chunks(parent_content: str) -> list[str]:
    """
    按 Markdown 标题切分子块：每个最小标题段落（如"### 深圳市"）单独成一个子块，
    不再像定长切分那样把不同标题下的内容混在一起；子块前面会拼上完整标题路径
    （如"广东省 > 深圳市"），保证脱离上下文也能看出这段内容属于哪个章节。
    单个标题段落如果还是过长，再用定长切分兜底，避免子块过大影响向量质量。
    :param parent_content: 父文档原文
    :return: 子块文本列表
    """
    # 第1步：创建一个"按标题切分"的切分器
    # headers_to_split_on=_MARKDOWN_HEADERS：告诉它遇到 # ## ### ...都要在这里切开
    # strip_headers=False：切完之后，标题行本身也保留在内容里（不去掉），方便我们看到"### 深圳市"这行字
    header_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=_MARKDOWN_HEADERS, strip_headers=False)
    # 第2步：真正执行切分，传入父文档全文，返回一个"文档片段"列表
    # 每个片段(doc)有两部分：doc.page_content(这段的文字内容)、doc.metadata(这段属于哪个标题，比如{"h2":"广东省","h3":"深圳市"})
    header_docs = header_splitter.split_text(parent_content)

    # 第3步：额外准备一个"定长切分器"，只有当某个标题段落自身文字太长时才会用到(兜底方案)
    fallback_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHILD_CHUNK_SIZE,       # 每个子块最多这么多字符
        chunk_overlap=CHILD_CHUNK_OVERLAP, # 相邻子块重叠这么多字符，防止语义被硬切断
        separators=["\n\n", "\n", "。", " ", ""],  # 优先按空行/换行/句号/空格切，实在不行按字符硬切
    )

    # 第4步：准备一个空列表，用来装最终切好的子块文字
    child_texts: list[str] = []
    # 第5步：遍历第2步切出来的每一个"标题段落"
    for doc in header_docs:
        # 把这个段落的标题层级(h1,h2,h3...)从metadata里按顺序取出来，中间用" > "连起来
        # 比如 metadata={"h2":"广东省","h3":"深圳市"} -> header_path="广东省 > 深圳市"
        # doc.metadata.get(f"h{level}") 取不到(这一级没有标题)就跳过，只留有值的层级
        header_path = " > ".join(
            doc.metadata[f"h{level}"] for level in range(1, 7) if doc.metadata.get(f"h{level}")
        )
        # 把标题路径拼在这段正文最前面，这样这个子块单独拿出来看也知道自己属于哪个省/市
        # 如果没有任何标题(header_path是空字符串)，就直接用原始内容，不拼前缀
        section_text = f"{header_path}\n{doc.page_content}" if header_path else doc.page_content
        # 去掉首尾多余的空白字符/换行
        section_text = section_text.strip()
        # 如果这一段清理完是空的(比如只有一个空标题、没有正文)，就跳过，不生成子块
        if not section_text:
            continue

        # 第6步：判断这一段长度是否在限制内
        if len(section_text) <= CHILD_CHUNK_SIZE:
            # 没超长，直接作为一个子块加入结果列表
            child_texts.append(section_text)
        else:
            # 超长了，用第3步准备的定长切分器再切一次，可能会切成好几个子块，一起加进结果列表
            child_texts.extend(fallback_splitter.split_text(section_text))

    # 第7步：最后再过滤一遍，确保返回的都是非空字符串(防御性写法，理论上前面已经处理过空的情况)
    return [chunk for chunk in child_texts if chunk.strip()]


# @step_log 是个装饰器：调用这个函数时会自动打印"[ingest_parent_document] 步骤开始/完成"日志，出异常也会自动记录
@step_log("ingest_parent_document")
def ingest_parent_document(parent_content: str, sync_to_redis: bool = False) -> int:
    """
    父子文档入库主流程：
    1. 父文档整篇写入 MySQL parent_document_t，拿到自增 id 作为 parent_id
    2. (选做) 同步这条父文档到 Redis，key=parent_id，value=content
    3. 父文档切分成子块，批量生成 dense/sparse 向量
    4. 子块连同 parent_id 写入 Milvus 子块集合
    :param parent_content: 父文档原文
    :param sync_to_redis: 是否同步写入 Redis（选做能力开关）
    :return: 父文档在 MySQL 中的主键 id（即 Milvus 子块里的 parent_id）
    """
    # 1. MySQL：父文档整篇入库
    # 先确保表存在(第一次运行时自动建表，之后调用直接跳过，不会重复建)
    ensure_parent_document_table()
    # 把父文档原文整篇插入MySQL，insert_parent_document内部返回这条记录的自增主键id
    # 这个id之后会作为parent_id，写进Milvus每个子块里，用来把子块和父文档关联起来
    parent_id = insert_parent_document(parent_content)

    # 2. 选做：同步到 Redis，供查询时优先读取
    # 只有调用方传入 sync_to_redis=True 时才会执行，默认不做(选做功能，按需开启)
    if sync_to_redis:
        sync_parent_to_redis(parent_id, parent_content)

    # 3. 切分子块 + 批量生成向量
    # 调用上面写好的函数，把父文档按markdown标题切成一个个子块文字
    child_texts = split_into_child_chunks(parent_content)
    # 如果切完一个子块都没有(比如父文档是空文本)，打印警告并提前返回，不再往Milvus写数据
    if not child_texts:
        logger.warning(f"parent_id={parent_id}的父文档切分后子块为空，跳过Milvus入库")
        return parent_id

    # 把所有子块文字一次性传给向量模型，批量生成稠密向量(dense)和稀疏向量(sparse)
    # 返回结果是 {"dense": [[向量1],[向量2],...], "sparse": [{...},{...},...]}，顺序和child_texts一一对应
    embeddings = generate_embeddings(child_texts)
    # 把每个子块文字和它对应的向量、parent_id组装成一个字典，凑成Milvus insert需要的数据格式
    # 用列表推导式循环 i = 0,1,2...(子块数量-1)，每次取第i个子块文字和第i个向量
    child_chunks = [
        {
            "parent_id": parent_id,                       # 关联的父文档id，之后查询时靠它回表拿完整原文
            "content": child_texts[i],                     # 这个子块本身的文字(带标题路径前缀)
            "dense_vector": embeddings["dense"][i],        # 这个子块对应的稠密向量
            "sparse_vector": embeddings["sparse"][i],      # 这个子块对应的稀疏向量
        }
        for i in range(len(child_texts))
    ]

    # 4. Milvus：子块批量入库
    # 确保子块集合(相当于关系型数据库里的"表")已经建好，不存在就自动创建schema和索引
    prepare_parent_child_collection()
    # 把组装好的子块数据列表一次性批量写入Milvus
    insert_child_chunks(child_chunks)

    # 打印一条汇总日志，方便在控制台确认这次入库了多少条子块、对应哪个parent_id
    logger.info(f"父子文档入库完成：parent_id={parent_id}，子块数={len(child_chunks)}")
    # 把parent_id返回给调用方(比如demo.py)，调用方可以拿它去做后续查询验证
    return parent_id
