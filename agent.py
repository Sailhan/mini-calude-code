import openai
import time
from config import LLM_MODEL_NAME, API_KEY, BASE_URL, EFFECTIVE_WINDOW
from tool_definitions import tool_definitions
from _01_AfterAgent.after_agent import AfterAgent
from before_agent import BeforeAgent
from prompt import build_system_prompt, build_user_context_reminder
from memory import start_memory_prefetch, format_memories_for_injection, MemoryPrefetch


class Agent():
    def __init__(self, model_name, api_key, base_url, show_thinking=False, permission_mode="default"):
        self.client = openai.OpenAI(api_key=api_key, base_url=base_url)
        self.model_name = model_name
        self.show_thinking = show_thinking
        self.messages = []
        self.is_processing = False
        self.last_api_call_time = 0.0
        self.total_input_tokens = 0
        self.total_cache_read_tokens = 0
        self.total_output_tokens = 0
        self.last_input_token_count = 0
        self.after_agent = AfterAgent(permission_mode=permission_mode)
        self.before_agent = BeforeAgent()
        # 记忆系统状态
        self._already_surfaced_memories: set[str] = set()
        self._session_memory_bytes = 0
        self._memory_prefetch: MemoryPrefetch | None = None

    def call_stream(self):
        return self.client.chat.completions.create(
            model=self.model_name,
            messages=self.messages,
            max_tokens=4096,
            stream=True,
            stream_options={"include_usage": True},
            tools=tool_definitions
        )

    def _build_side_query(self):
        """构建语义召回用的 sideQuery 函数"""
        client = self.client
        model_name = self.model_name

        def side_query_fn(system: str, user_message: str) -> str:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_message},
                ],
                max_tokens=500,
            )
            return response.choices[0].message.content or ""
        return side_query_fn

    def _start_memory_prefetch_for_turn(self, user_message: str, messages: list) -> None:
        """记忆预取，在loop之前调用"""
        self._consume_memory_prefetch_if_ready(messages)  # 检查是否准备好？什么准备好？
        if not hasattr(self, 'after_agent') or not self.after_agent:
            return
        sq = self._build_side_query()
        if sq:
            self._memory_prefetch = start_memory_prefetch(
                user_message, sq,
                self._already_surfaced_memories, self._session_memory_bytes,
            )
        
    def _consume_memory_prefetch_if_ready(self, messages: list) -> None:
        pf = self._memory_prefetch
        if not (pf and pf.settled and not pf.consumed):
            return
        pf.consumed = True
        memories = pf.result()
        if not memories:
            return
        for m in memories:
            self._already_surfaced_memories.add(m.path)
            self._session_memory_bytes += len(m.content.encode())
        injection = format_memories_for_injection(memories)
        if injection:
            messages.append({"role": "user", "content": injection})

    def chat(self, userMessage):
        from main import _with_retry
        
        self.messages.append({"role": "user", "content": userMessage})
        if not any(msg.get("role") == "system" for msg in self.messages):
            self.messages.insert(0, {"role": "system", "content": build_system_prompt()})

        reminder = build_user_context_reminder()  # NOTE：构建提示信息，包含日期、用户自定义prompt等（项目级，用户级）
        if reminder:
            self.messages[-1]["content"] = reminder + "\n\n" + self.messages[-1]["content"]  # 这个信息会加到第一条用户信息的最前面  TODO：为什么？

        # 启动记忆预取（与第一次模型调用并行）
        self._start_memory_prefetch_for_turn(userMessage, self.messages)  # 后台线程执行，同样是调用LLM判断哪个记忆对现在有帮助，

        # Tier 4: 在 turn 边界做 LLM 摘要压缩（只执行一次）
        self.messages = self.before_agent.context_manager.maybe_compact(
            self.messages, self.client, self.model_name,
            self.last_input_token_count, EFFECTIVE_WINDOW
        )

        max_loop_count = 20
        loop_count = 0
        while loop_count < max_loop_count:
            loop_count += 1

            # 非阻塞消费记忆预取结果
            self._consume_memory_prefetch_if_ready(self.messages)

            # Tier 1-3: 每次 API 调用前做轻量上下文压缩
            self.messages = self.before_agent.prepare(
                self.messages, self.last_api_call_time,
                self.last_input_token_count, EFFECTIVE_WINDOW
            )

            self.is_processing = True
            stream = _with_retry(self.call_stream)
            self.last_api_call_time = time.time()
            messages, usage = self.after_agent.process_stream(stream, self.is_processing)
            self.is_processing = False

            if usage:
                prompt_tokens = usage.get("prompt_tokens", 0) or 0
                completion_tokens = usage.get("completion_tokens", 0) or 0
                total_tokens = usage.get("total_tokens", 0) or 0
                cached_tokens = 0
                details = usage.get("prompt_tokens_details")
                if details:
                    cached_tokens = details.get("cached_tokens", 0) or 0

                # OpenAI 的 prompt_tokens 已包含缓存部分，这里只累加未缓存输入
                uncached_input = prompt_tokens - cached_tokens
                self.total_input_tokens += uncached_input
                self.total_cache_read_tokens += cached_tokens
                self.total_output_tokens += completion_tokens
                # total_tokens = prompt_tokens + completion_tokens，已含缓存，用于窗口利用率
                self.last_input_token_count = total_tokens

            self.messages.extend(messages)

            if not self.after_agent.parser.tool_calls:
                break

    def history(self):
        return self.messages

    def load_history(self, messages):
        self.messages = messages

    def clear_history(self):
        self.messages = []

    def compact(self):
        before = len(self.messages)
        self.messages = self.before_agent.context_manager.maybe_compact(
            self.messages, self.client, self.model_name,
            self.last_input_token_count, EFFECTIVE_WINDOW
        )
        after = len(self.messages)
        if after < before:
            return f"Context compacted: {before} -> {after} messages"
        return "(no need to compact)"