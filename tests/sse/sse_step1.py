import asyncio
from fastapi import FastAPI, BackgroundTasks
from fastapi.responses import StreamingResponse,FileResponse
from starlette.middleware.cors import CORSMiddleware

app = FastAPI()

# fastapi提供的中间件! 快速添加响应头的中间件!
# 后端解决
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # 允许所有组织访问 ip地址  192.168.6.102 ,
    allow_methods=["*"], # 允许所有的请求方式 get post ..
    allow_headers=["*"], # 允许所有的请求头传递  a b c
)


# 定义一个 GET 接口，路径：/simple_stream
# 这是一个 SSE 服务端推送接口
@app.get("/simple_stream")
async def simple_stream():
    # 定义一个 异步生成器函数，用来源源不断产生消息
    # 这是核心：yield 一条一条推送数据，不会一次性返回
    async def event_generator():
        # 循环 5 次，推送 5 条消息
        for i in range(5):
            # SSE 协议标准格式：
            # data: 消息内容\n\n
            # 必须以 data: 开头，必须用 \n\n 表示本条消息结束
            yield f"data: 这是第{i + 1}条测试消息\n\n"
            # 异步等待 1 秒，模拟每隔1秒推送一条消息
            await asyncio.sleep(1)

    # 返回 StreamingResponse，实现流式推送
    # media_type="text/event-stream" 告诉浏览器这是 SSE 服务端推送
    return StreamingResponse(
        event_generator(),  # 传入异步生成器，源源不断产出数据
        media_type="text/event-stream"  # 声明 SSE 格式
    )


@app.get("/html")
def ret_html():
    return FileResponse(
        path="sse_step1.html",
        media_type="text/html"
    )




@app.get("/stream2")
async def stream():
    async def event_generator():
        for i in range(3):
            yield "event: progress\n"
            yield f"data: 第{i + 1}步处理中\n\n"
            await asyncio.sleep(1)

        yield "event: complete\n"
        yield "data: 全部处理完成\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# todo: 演示队列 抛弃循环+sleep


# 核心优化：用异步队列存储每个会话的待推送数据（替代列表+轮询）
task_queues = {}

# 异步耗时任务：直接往队列丢数据，不用列表累加
async def long_task(session_id: str):
    # 为当前会话创建专属队列
    queue = asyncio.Queue()
    task_queues[session_id] = queue

    # 模拟5秒处理，每秒生成1条结果并丢进队列
    # 模拟 节点调用 -> add - add
    for i in range(5):
        msg = f"会话{session_id}处理结果{i + 1}"
        await queue.put(msg)  # 把数据丢进队列
        await asyncio.sleep(1)
    # 关键：丢一个"结束标记"，告诉SSE可以停止了
    await queue.put(None)



# 提交任务接口（逻辑不变）
# 模拟提问 前端提问
@app.get("/submit/{session_id}")
async def submit_task(session_id: str, background_tasks: BackgroundTasks):
    # 1. 接收参数
    # 2. 执行异步图对象 -> 数据存储到队列
    background_tasks.add_task(long_task, session_id)
    # 3. 立即返回结果
    return {"message": "任务已启动", "session_id": session_id}


# 简化后的SSE接口：直接从队列取数据，没有轮询！
@app.get("/stream/{session_id}")
async def stream_result(session_id: str):
    async def event_generator():
        # 获取当前会话的队列（没有则等待任务创建）
        while session_id not in task_queues:
            await asyncio.sleep(0.1)
        queue = task_queues[session_id]

        # 核心：循环从队列取数据，有数据就推，收到结束标记就停
        while True:
            msg = await queue.get()  # 阻塞等待队列数据（比轮询高效）
            if msg is None:  # 收到结束标记，退出循环
                break
            yield f"data: {msg}\n\n"  # 推送数据

    return StreamingResponse(event_generator(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)