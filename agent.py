import openai
import time
from config import LLM_MODEL_NAME, API_KEY, BASE_URL
from tool_definitions import tool_definitions
from _01_AfterAgent.after_agent import AfterAgent
from before_agent import BeforeAgent
from prompt import build_system_prompt, build_user_context_reminder


class Agent():
    def __init__(self, model_name, api_key, base_url, show_thinking=False, permission_mode="default"):
        self.client = openai.OpenAI(api_key=api_key, base_url=base_url)
        self.model_name = model_name
        self.show_thinking = show_thinking
        self.messages = []
        self.is_processing = False
        self.last_api_call_time = 0.0
        self.after_agent = AfterAgent(permission_mode=permission_mode)
        self.before_agent = BeforeAgent()

    def call_stream(self):
        return self.client.chat.completions.create(
            model=self.model_name,
            messages=self.messages,
            max_tokens=4096,
            stream=True,
            tools=tool_definitions
        )

    def chat(self, userMessage):
        from main import _with_retry
        
        self.messages.append({"role": "user", "content": userMessage})
        if not any(msg.get("role") == "system" for msg in self.messages):
            self.messages.insert(0, {"role": "system", "content": build_system_prompt()})

        reminder = build_user_context_reminder()
        if reminder:
            self.messages[-1]["content"] = reminder + "\n\n" + self.messages[-1]["content"]

        # Tier 4: 在 turn 边界做 LLM 摘要压缩（只执行一次）
        self.messages = self.before_agent.context_manager.maybe_compact(
            self.messages, self.client, self.model_name
        )

        max_loop_count = 20
        loop_count = 0
        while loop_count < max_loop_count:
            loop_count += 1

            # Tier 1-3: 每次 API 调用前做轻量上下文压缩
            self.messages = self.before_agent.prepare(self.messages, self.last_api_call_time)

            self.is_processing = True
            stream = _with_retry(self.call_stream)
            self.last_api_call_time = time.time()
            messages = self.after_agent.process_stream(stream, self.is_processing)
            self.is_processing = False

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
            self.messages, self.client, self.model_name
        )
        after = len(self.messages)
        if after < before:
            return f"Context compacted: {before} -> {after} messages"
        return "(no need to compact)"