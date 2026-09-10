import json
from typing import Callable, Any
from config import DEST, FUNC


class StreamingParser:
    def __init__(self, router: Callable[[DEST, FUNC, Any], None]):
        self.content = ""
        self.reasoning_content = ""
        self.tool_calls = {}
        self.finish_reason = None  #NOTE：暂时不知道干什么用的
        self.usage = None

        self.printed_thinking_header = False
        self.printed_agent_header = False
        self.on_complete_tool = None
        self._completed_tools = set()

        self.router = router

    def reset(self):
        self.content = ""
        self.reasoning_content = ""
        self.tool_calls.clear()
        self.finish_reason = None  #NOTE：暂时不知道干什么用的
        self.usage = None

        self.printed_thinking_header = False
        self.printed_agent_header = False
        self.on_complete_tool = None
        self._completed_tools = set()


    async def receive(self, chunk):
        delta = chunk.choices[0].delta if chunk.choices else None
        if not delta:
            # 处理usage
            if hasattr(chunk, 'usage') and chunk.usage and not self.usage:
                usage_obj = chunk.usage
                prompt_details = getattr(usage_obj, 'prompt_tokens_details', None)
                cached_tokens = getattr(prompt_details, 'cached_tokens', 0) if prompt_details else 0
                self.usage = {
                    "prompt_tokens": usage_obj.prompt_tokens,
                    "completion_tokens": getattr(usage_obj, 'completion_tokens', None),
                    "total_tokens": getattr(usage_obj, 'total_tokens', None),
                    "prompt_tokens_details": {
                        "cached_tokens": cached_tokens,
                    },
                }
                if hasattr(chunk, 'finish_reason') and chunk.finish_reason:
                    self.finish_reason = chunk.finish_reason
            return

        if hasattr(delta, "reasoning_content") and delta.reasoning_content:
            cleaned = delta.reasoning_content  # TODO: 试试不清理会怎么样
            self.reasoning_content += cleaned
            await self.router('printer', 'print_think_text', cleaned)

        
        if hasattr(delta, 'content') and delta.content:
            self.content += delta.content
            if not self.printed_agent_header:
                await self.router('printer', 'print_agent_header')
                self.printed_agent_header = True
            await self.router('printer', 'print_assistant_text', delta.content)

        if hasattr(delta, 'tool_calls') and delta.tool_calls:
            for tc in delta.tool_calls:
                if tc.index not in self.tool_calls:
                    self.tool_calls[tc.index] = {
                        "index": tc.index,
                        "id": tc.id or "",
                        "function_name": tc.function.name or "",
                        "function_args": tc.function.arguments or "",
                        "type": tc.type,
                    }
                else:
                    if tc.function.name:
                        self.tool_calls[tc.index]["function_name"] += tc.function.name
                    if tc.function.arguments:
                        self.tool_calls[tc.index]["function_args"] += tc.function.arguments

                current_tc = self.tool_calls.get(tc.index)
                if (current_tc and current_tc.get('id')
                    and current_tc['id'] not in self._completed_tools
                    and current_tc.get('function_name')
                    and self._is_complete_json(current_tc.get('function_args', ''))):
                    # 发送执行工具的信号，是否应该执行，执行后的结果都由toolExecutor处理
                    await self.router('executor', 'execute_tool', current_tc)


        if hasattr(chunk, 'finish_reason') and chunk.finish_reason:
            self.finish_reason = chunk.finish_reason

    @staticmethod
    def _is_complete_json(s):
        s = s.strip()
        if not s:
            return False
        try:
            json.loads(s)
            return True
        except:
            return False