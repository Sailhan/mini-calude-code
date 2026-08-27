from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
import os
import json

app = FastAPI(title="Mini Claude Code Web")

static_dir = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
async def index():
    return FileResponse(os.path.join(static_dir, "index.html"))


@app.post("/chat")
async def chat(request: dict):
    from agent import Agent
    from main import _with_retry
    from after_agent import AfterAgent
    from config import LLM_MODEL_NAME, API_KEY, BASE_URL
    from printer import TOOL_ICONS, _get_tool_summary

    agent = Agent(LLM_MODEL_NAME, API_KEY, BASE_URL)

    async def generate():
        agent.messages.append({"role": "user", "content": request["message"]})
        if not any(msg.get("role") == "system" for msg in agent.messages):
            agent.messages.insert(0, {"role": "system", "content": "You are Mini Claude Code, a small coding assistant."})

        while True:
            stream_chunks = []

            def _call_stream():
                nonlocal stream_chunks
                after = AfterAgent()
                stream = agent.call_stream()

                for chunk in stream:
                    delta = chunk.choices[0].delta if chunk.choices else None

                    if delta and hasattr(delta, "reasoning_content") and delta.reasoning_content:
                        cleaned = ' '.join(delta.reasoning_content.split())
                        stream_chunks.append(('thinking', cleaned))
                        after.parser.receive(chunk)

                    elif delta and hasattr(delta, 'content') and delta.content:
                        stream_chunks.append(('content', delta.content))
                        after.parser.receive(chunk)

                    elif delta and hasattr(delta, 'tool_calls') and delta.tool_calls:
                        after.parser.receive(chunk)

                early_results = after.executor.get_early_results()
                after.parser.finish(early_results)
                return after.parser, early_results

            parsed, early_results = _with_retry(_call_stream)

            for chunk_type, chunk_data in stream_chunks:
                yield f"data: {json.dumps({'type': chunk_type, 'content': chunk_data}, ensure_ascii=False)}\n\n"

            assistant_msg = {"role": "assistant"}
            if parsed.content:
                assistant_msg["content"] = parsed.content
            if parsed.tool_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["function_name"],
                            "arguments": tc["function_args"]
                        }
                    }
                    for tc in parsed.tool_calls.values()
                ]

                executor = ToolExecutor.__new__(ToolExecutor)
                from tool_executor import SAFE_TOOLS
                safe_tools = []
                unsafe_tools = []
                
                for tc in parsed.tool_calls.values():
                    if tc.get('id') and tc.get('id') in early_results:
                        agent.messages.append(early_results[tc['id']])
                    elif tc.get('function_name') in SAFE_TOOLS:
                        safe_tools.append(tc)
                    else:
                        unsafe_tools.append(tc)

                    if tc.get('id'):
                        try:
                            function_args = json.loads(tc['function_args'])
                        except:
                            function_args = {}
                        icon = TOOL_ICONS.get(tc['function_name'], '🔧')
                        summary = _get_tool_summary(tc['function_name'], function_args)
                        yield f"data: {json.dumps({'type': 'tool_call', 'tool': {'icon': icon, 'name': tc['function_name'], 'summary': summary}}, ensure_ascii=False)}\n\n"

                if safe_tools or unsafe_tools:
                    import concurrent.futures
                    from tool_definitions import execute_tool as exec_tool
                    from printer import print_tool_result

                    def _exec_single(tc):
                        fname = tc["function_name"]
                        try:
                            fargs = json.loads(tc['function_args'])
                        except:
                            fargs = {}
                        res = exec_tool(fname, fargs)
                        print_tool_result(fname, res)
                        return {"role": "tool", "tool_call_id": tc["id"], "content": res}

                    if safe_tools:
                        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                            futures = [pool.submit(_exec_single, tc) for tc in safe_tools]
                            for f in concurrent.futures.as_completed(futures):
                                agent.messages.append(f.result(timeout=30))

                    for tc in unsafe_tools:
                        agent.messages.append(_exec_single(tc))

            agent.messages.append(assistant_msg)
            yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"

            if not parsed.tool_calls:
                break

    return StreamingResponse(generate(), media_type="text/event-stream")


if __name__ == "__main__":
    print("🚀 启动 Mini Claude Code Web 界面")
    print("   访问 http://localhost:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)