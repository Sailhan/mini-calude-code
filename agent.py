import openai
from config import LLM_MODEL_NAME, API_KEY, BASE_URL
from tool_definitions import tool_definitions
from after_agent import AfterAgent


class Agent():
    def __init__(self, model_name, api_key, base_url, show_thinking=False):
        self.client = openai.OpenAI(api_key=api_key, base_url=base_url)
        self.model_name = model_name
        self.show_thinking = show_thinking
        self.messages = []
        self.is_processing = False
        self.after_agent = AfterAgent()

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
            self.messages.insert(0, {"role": "system", "content": "You are Mini Claude Code, a small coding assistant that helps with software tasks. Use the tools to read and change files. Keep answers short."})

        max_loop_count = 20
        loop_count = 0
        while loop_count < max_loop_count:
            loop_count += 1
            self.is_processing = True
            stream = _with_retry(self.call_stream)
            messages = self.after_agent.process_stream(stream, self.is_processing)
            self.is_processing = False

            self.messages.extend(messages)
            # assistant_msg = self.after_agent.build_message(parsed)
            # self.messages.append(assistant_msg)

            if not self.after_agent.parser.tool_calls:
                break
            # 工具是不是执行了两次，一次是在解析回复的时候，解析出来一个执行一个，这里after_agent又全部执行了一次
            # tool_results = self.after_agent.execute_tools(parsed)
            # self.messages.extend(tool_results)

    def history(self):
        return self.messages

    def load_history(self, messages):
        self.messages = messages

    def clear_history(self):
        self.messages = []

    def compact(self, keep_last_n=10):
        """压缩上下文：保留 system prompt + 最近 N 条消息"""
        if len(self.messages) <= keep_last_n:
            return
        
        system_msgs = [msg for msg in self.messages if msg.get("role") == "system"]
        recent_msgs = self.messages[-keep_last_n:]
        
        self.messages = system_msgs + recent_msgs
        return f"Context compacted: kept {len(system_msgs)} system message(s) + {len(recent_msgs)} recent messages"