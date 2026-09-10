from _01_AfterAgent.streaming_parser import StreamingParser
from _01_AfterAgent.tool_executor import ToolExecutor
from config import DEST, FUNC
from _01_AfterAgent.printer import Printer
from permissions import PermissionContext
import os
        

class AfterAgent:
    def __init__(self, permission_mode="default"):
        self.parser = StreamingParser(self.router)
        self.executor = ToolExecutor(self.router)
        self.printer = Printer()
        self.permission_ctx = PermissionContext(mode=permission_mode)

    async def process_stream(self, stream, is_processing=True):
        self.printer.reset()
        self.executor.reset()
        self.parser.reset()

        async for chunk in stream:
            if not is_processing:
                break
            if os.getenv("VSCODE_DEBUG")=="1":
                import json
            await self.parser.receive(chunk)

        message = [self.build_message()]  # 整理LLM回复到message
        tool_results = await self.executor.collect_results()
        if tool_results:
            message.extend(tool_results)  # 加上工具结果

        return message, self.parser.usage

    async def router(self, dest: DEST, func: FUNC, *args, **kwargs):
        if hasattr(self, dest):
            dst = getattr(self, dest)
            if hasattr(dst, func):
                fn = getattr(dst, func)
                result = fn(*args, **kwargs)
                if hasattr(result, '__await__'):
                    return await result
                return result
        else:
            raise ValueError(f"Unknown destination: {dest} or wrong function: {func}")

    def build_message(self):
        msg = {"role": "assistant"}
        if self.parser.content:
            msg["content"] = self.parser.content
        if self.parser.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": tc["id"],
                    "type": "function",
                    "function": {
                        "name": tc["function_name"],
                        "arguments": tc["function_args"]
                    }
                }
                for tc in self.parser.tool_calls.values()
            ]
        return msg