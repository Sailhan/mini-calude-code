from context_manager import ContextManager


class BeforeAgent:

    def __init__(self):
        self.context_manager = ContextManager()

    def prepare(self, messages: list, last_api_call_time: float,
                last_input_token_count: int = 0, effective_window: int = 111072) -> list:
        """
            Tier 1-3 轻量压缩管道，每次 API 调用前执行。
            顺序：Budget → Snip → Microcompact
            Budget 先压缩大结果，让 Snip 的去重判断更准确；
            Microcompact 最后在时间条件满足时无差别清理。

                        轻量压缩，该函数在每次chat开始时调用，
            第三个，非系统消息过多时，保留最近的消息（这个消息可能被上面第二部瘦身过），其余清空设置为placeholder
            第二个，非系统消息数量过多时，对 tool 的执行结果瘦身，只保留结果的开头和结尾。
            第一个，如果超过一定时间没有调用API对话，将部分 tool 的结果清空，保留最近几个
            
            
        """
        # Tier 1: 基于 token 利用率动态缩减工具结果
        messages = self.context_manager.budget_tool_results(
            messages, last_input_token_count, effective_window
        )
        # Tier 2: 替换过时的工具结果
        messages = self.context_manager.snip_stale_results(messages)
        # Tier 3: 缓存冷启动时激进清理
        messages = self.context_manager.microcompact(messages, last_api_call_time)
        return messages

    async def prepare_with_compact(self, messages: list, client, model_name: str,
                             last_api_call_time: float) -> list:
        messages = await self.context_manager.maybe_compact(messages, client, model_name)
        messages = self.prepare(messages, last_api_call_time)
        return messages