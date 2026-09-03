from context_manager import ContextManager


class BeforeAgent:

    def __init__(self):
        self.context_manager = ContextManager()

    def prepare(self, messages: list, last_api_call_time: float) -> list:
        """
            轻量压缩，该函数在每次chat开始时调用，
            第一个，如果超过一定时间没有调用API对话，将部分 tool 的结果清空，保留最近几个
            第二个，非系统消息数量过多时，对 tool 的执行结果瘦身，只保留结果的开头和结尾。
            第三个，非系统消息过多时，保留最近的消息（这个消息可能被上面第二部瘦身过），其余清空设置为placeholder
        """
        messages = self.context_manager.microcompact(messages, last_api_call_time)
        messages = self.context_manager.budget_tool_results(messages)
        messages = self.context_manager.snip_stale_results(messages)
        return messages

    def prepare_with_compact(self, messages: list, client, model_name: str,
                             last_api_call_time: float) -> list:
        messages = self.context_manager.maybe_compact(messages, client, model_name)
        messages = self.prepare(messages, last_api_call_time)
        return messages