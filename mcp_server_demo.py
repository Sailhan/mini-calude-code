"""
一个演示用的 MCP 服务器，提供 3 个工具：
  - add: 两数相加
  - echo: 回显文本
  - get_time: 获取当前时间

通过 stdin/stdout 进行 JSON-RPC 通信，每行一个 JSON 消息。
"""

import sys
import json
from datetime import datetime


def handle_request(msg: dict) -> dict | None:
    """处理单个 JSON-RPC 请求/通知，返回响应（通知则返回 None）。"""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params", {})

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "demo-server", "version": "1.0.0"},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "tools": [
                    {
                        "name": "add",
                        "description": "两个整数相加，返回结果",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "a": {"type": "integer", "description": "第一个数"},
                                "b": {"type": "integer", "description": "第二个数"},
                            },
                            "required": ["a", "b"],
                        },
                    },
                    {
                        "name": "echo",
                        "description": "回显输入的文本",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string", "description": "要回显的文本"},
                            },
                            "required": ["text"],
                        },
                    },
                    {
                        "name": "get_time",
                        "description": "获取当前服务器时间",
                        "inputSchema": {
                            "type": "object",
                            "properties": {},
                        },
                    },
                ]
            },
        }

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {})
        result_text = ""

        if tool_name == "add":
            a = arguments.get("a", 0)
            b = arguments.get("b", 0)
            result_text = f"{a} + {b} = {a + b}"

        elif tool_name == "echo":
            text = arguments.get("text", "")
            result_text = f"[Echo] {text}"

        elif tool_name == "get_time":
            result_text = f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

        else:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
            }

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": result_text}],
            },
        }

    # 通知（无 id），不响应
    if msg_id is None:
        return None

    # 未知方法
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Unknown method: {method}"},
    }


def main():
    """从 stdin 逐行读取 JSON-RPC 请求，处理后写入 stdout。"""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        response = handle_request(msg)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()