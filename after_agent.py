from stream_response import StreamResponse
from tool_executor import ToolExecutor
from config import DEST, FUNC
from printer import Printer
        

class AfterAgent:
    def __init__(self):
        self.parser = StreamResponse(self.router)
        self.executor = ToolExecutor(self.router)
        self.printer = Printer()

    def process_stream(self, stream, is_processing=True):
        self.printer.reset()
        self.executor.reset()
        self.parser.reset()

        for chunk in stream:
            if not is_processing:
                break
            self.parser.receive(chunk)

        message = [self.build_message()]  # 整理LLM回复到message
        tool_results = self.executor.tool_results
        if tool_results:
            message.extend(tool_results)  # 加上工具结果

        # tool_results = self.executor.tool_results  # 获取工具执行结果
        # early_results = self.executor.get_early_results()
        # self.parser.finish(early_results)
        return message

    def router(self, dest: DEST, func: FUNC, *args, **kwargs):
        if hasattr(self, dest):
            dst = getattr(self, dest)
            if hasattr(dst, func):
                getattr(dst, func)(*args, **kwargs)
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

    def execute_tools(self, parsed):
        if not parsed.tool_calls:
            return []
        return self.executor.run_all(parsed.tool_calls)