
from app.process.query.agent.main_graph import query_app
from app.process.query.agent.state import create_query_default_state
from app.shared.runtime.logger import logger
import json

query_state = create_query_default_state(
    session_id="9527",
    original_query="他好用吗?",
    is_stream=False
)

state = query_app.invoke(query_state)
logger.info(f"执行后的输出结果: \n {json.dumps(state,indent=4,ensure_ascii=False)}")

query_app.get_graph().print_ascii()