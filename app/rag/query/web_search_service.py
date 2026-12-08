import asyncio
import json
import time

from agents.mcp import MCPServerStreamableHttp

from app.process.query.agent.state import QueryGraphState
from app.shared.runtime.logger import logger
from app.infra.config.providers import infra_config

# 支持的联网搜索工具,按优先级排列 (连接后根据服务端 list_tools 自动选择,换服务只需改 .env 地址)
#   bailian_web_search : 百炼 联网搜索(通义实验室)  https://dashscope.aliyuncs.com/api/v1/mcps/WebSearch/mcp
#   webSearchPrime     : 智谱官方 联网搜索         https://open.bigmodel.cn/api/mcp/web_search_prime/mcp
#   webSearchStd       : 智谱 联网搜索 标准版
SUPPORTED_WEB_SEARCH_TOOLS = ["bailian_web_search", "webSearchPrime", "webSearchStd"]
# 智谱建议搜索内容不超过 70 个字符
ZHIPU_QUERY_MAX_LENGTH = 70
WEB_SEARCH_COUNT = 5


def get_data_and_validate(state) -> str:
    rewritten_query = state.get("rewritten_query")
    if not rewritten_query:
        logger.error(f"重写的问题为空,业务无法继续,提前终止!")
        raise ValueError(f"重写的问题为空,业务无法继续,提前终止!")
    return rewritten_query

def pick_web_search_tool(tools) -> tuple[str, str, bool] | None:
    """
    从服务端提供的工具中选出联网搜索工具
    :return: (工具名, 查询参数名, 是否支持count参数) , 没有可用工具返回 None
    """
    tool_map = {tool.name: tool for tool in tools}
    for tool_name in SUPPORTED_WEB_SEARCH_TOOLS:
        tool = tool_map.get(tool_name)
        if not tool:
            continue
        schema = tool.inputSchema or {}
        properties = schema.get("properties", {})
        # 查询参数名不写死: 百炼叫 query , 智谱叫 search_query -> 取第一个必填的字符串参数
        string_params = [name for name, prop in properties.items() if prop.get("type") == "string"]
        query_param = next((name for name in schema.get("required", []) if name in string_params), None)
        query_param = query_param or next(iter(string_params), None)
        if not query_param:
            continue
        return tool_name, query_param, "count" in properties
    return None

async def open_ai_mcp(rewritten_query):

    mcp_base_url = infra_config.mcp_config.mcp_base_url
    if mcp_base_url and mcp_base_url.rstrip("/").endswith("/sse"):
        logger.warning(f"联网搜索只支持 Streamable HTTP 连接,当前地址是 SSE 地址,大概率无法连接:{mcp_base_url}")

    # 1. 链接mcp服务 (Streamable HTTP)
    mcp_server = MCPServerStreamableHttp(
        name="Streamable HTTP Python Server",
        params={
            "url": mcp_base_url,
            "headers": {"Authorization": f"Bearer {infra_config.mcp_config.api_key}"},
            "timeout": 50,
        },
        cache_tools_list=True,
        max_retry_attempts=3,
    )
    try:
        # 2. mcp服务链接
        await mcp_server.connect()
        # 3. 根据服务端提供的工具,自动选择搜索工具和参数名
        picked = pick_web_search_tool(await mcp_server.list_tools())
        if not picked:
            logger.warning(f"{mcp_base_url} 没有提供支持的联网搜索工具:{SUPPORTED_WEB_SEARCH_TOOLS}")
            return None
        tool_name, query_param, has_count = picked
        query = rewritten_query if tool_name == "bailian_web_search" else rewritten_query[:ZHIPU_QUERY_MAX_LENGTH]
        arguments = {query_param: query}
        if has_count:
            arguments["count"] = WEB_SEARCH_COUNT
        logger.info(f"联网搜索使用工具:{tool_name},参数:{list(arguments)}")
        # 4. mcp工具调用
        mcp_result = await mcp_server.call_tool(tool_name=tool_name, arguments=arguments)
        return mcp_result
    except Exception as e:
        logger.exception(f"mcp调用发生问题,问题:{str(e)}")
        return None
    finally:
        # 5. 清空链接
        await mcp_server.cleanup()

def parse_web_search_result(mcp_result) -> list[dict]:
    """
    解析联网搜索返回结果,并转换成下游 rerank 需要的字段格式 [{title, url, snippet}]
    百炼返回: {"pages":[{"title":..., "url":..., "snippet":...}]}
    智谱返回(被二次转义的 JSON 字符串): "[{\"title\":..., \"link\":..., \"content\":...}]"
    """
    # 1. 结果为空或服务端返回错误
    if mcp_result is None:
        logger.warning(f"联网搜索没有拿到结果,返回空列表,不影响其他检索!")
        return []
    if getattr(mcp_result, "isError", False) or not mcp_result.content:
        logger.warning(f"联网搜索返回错误或内容为空:{mcp_result},返回空列表!")
        return []
    # 2. 取出文本内容 todo 注意: 外层都是属性,不是字典
    text = mcp_result.content[0].text
    try:
        data = json.loads(text)
        # 智谱返回的是 JSON 字符串再被转义一次,需要再 loads 一次才能拿到列表
        if isinstance(data, str):
            data = json.loads(data)
    except (json.JSONDecodeError, TypeError):
        logger.warning(f"联网搜索结果不是合法JSON,返回空列表!原始内容:{str(text)[:200]}")
        return []
    # 百炼 {pages:[...]} 格式
    if isinstance(data, dict):
        data = data.get("pages", [])
    if not isinstance(data, list):
        logger.warning(f"联网搜索结果格式无法识别,返回空列表!类型:{type(data).__name__}")
        return []
    # 3. 字段统一 智谱 link -> url , content -> snippet
    web_search_docs = []
    for item in data:
        if not isinstance(item, dict):
            continue
        snippet = item.get("snippet") or item.get("content")
        if not snippet:
            continue
        web_search_docs.append({
            "title": item.get("title"),
            "url": item.get("url") or item.get("link"),
            "snippet": snippet,
        })
    return web_search_docs

def search_by_web(state: QueryGraphState) -> list[dict]:
    """
    网络搜索服务：
    1. 通过 MCP 协议(Streamable HTTP)异步调用联网搜索 (百炼 / 智谱,由 .env 地址决定)
    2. 将用户的查询转化为实时的、结构化的网络搜索结果
    3. 包含标题、链接和摘要
    4. 回写 web_search_docs (调用失败时为空列表)
    """
    #3. 获取并校验参数(state) -> rewritten_query
    rewritten_query = get_data_and_validate(state)
    # 4. async 使用openai提供mcp方式进行调用(rewritten_query) -> 查询结果
    start_ts = time.time()
    mcp_result = asyncio.run(open_ai_mcp(rewritten_query))
    # 5. 结果解析并转换字段
    web_search_docs = parse_web_search_result(mcp_result)
    logger.info(f"联网搜索完成,结果条数:{len(web_search_docs)},耗时:{int((time.time() - start_ts) * 1000)}ms")
    #6. 返回列表即可
    return web_search_docs
