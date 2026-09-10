import asyncio
import json
import os
import uuid
from pathlib import Path

import openai
import time
from config import LLM_MODEL_NAME, API_KEY, BASE_URL, EFFECTIVE_WINDOW
from tool_definitions import tool_definitions
from _01_AfterAgent.after_agent import AfterAgent
from before_agent import BeforeAgent
from prompt import build_system_prompt, build_user_context_reminder, build_plan_mode_prompt
from memory import start_memory_prefetch, format_memories_for_injection, MemoryPrefetch
from mcp_client import McpManager
class Agent():
    def __init__(self, model_name, api_key, base_url, show_thinking=False, permission_mode="default",
                 custom_system_prompt=None, custom_tools=None, is_sub_agent=False):
        self.client = openai.AsyncOpenAI(api_key=api_key, base_url=base_url)
        self.api_key = api_key
        self.base_url = base_url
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

        # 子 Agent 支持
        self.is_sub_agent = is_sub_agent
        self.tools = custom_tools if custom_tools is not None else tool_definitions
        self._base_system_prompt = custom_system_prompt or build_system_prompt()

        # MCP 集成
        self._mcp_manager = McpManager()
        self._mcp_initialized = False

        # Plan Mode 状态
        self.mode = permission_mode  # "default" | "plan"，plan 模式下 agent 只读
        self._pre_plan_mode: str | None = None  # 进入 plan 前的权限模式
        self._plan_file_path: str | None = None  # plan 文件路径
        self._context_cleared: bool = False  # 审批时是否清空了上下文
        self._plan_approval_fn = None  # 外部注入的审批回调
        self._session_id: str = uuid.uuid4().hex[:12]  # 会话 ID，用于生成 plan 文件名

    async def call_stream(self, tools=None):
        return await self.client.chat.completions.create(
            model=self.model_name,
            messages=self.messages,
            max_tokens=4096,
            stream=True,
            stream_options={"include_usage": True},
            tools=tools if tools is not None else self.tools
        )

    async def _build_side_query(self):
        """构建语义召回用的 sideQuery 函数"""
        client = self.client
        model_name = self.model_name

        async def side_query_fn(system: str, user_message: str) -> str:
            response = await client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_message},
                ],
                max_tokens=500,
            )
            return response.choices[0].message.content or ""
        return side_query_fn

    async def _start_memory_prefetch_for_turn(self, user_message: str, messages: list) -> None:
        """记忆预取，在loop之前调用"""
        self._consume_memory_prefetch_if_ready(messages)  # 检查是否准备好？什么准备好？
        if not hasattr(self, 'after_agent') or not self.after_agent:
            return
        sq = await self._build_side_query()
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

    async def chat(self, userMessage):
        from main import _with_retry_async
        
        self.messages.append({"role": "user", "content": userMessage})
        if not any(msg.get("role") == "system" for msg in self.messages):
            self.messages.insert(0, {"role": "system", "content": self._base_system_prompt})

        # 懒加载 MCP 连接（仅主 Agent，子 Agent 不连接 MCP）
        if not self._mcp_initialized and not self.is_sub_agent:
            self._mcp_initialized = True
            try:
                await self._mcp_manager.load_and_connect()
                mcp_defs = self._mcp_manager.get_tool_definitions()
                if mcp_defs:
                    self.tools = self.tools + mcp_defs
            except Exception as e:
                print(f"[mcp] Init failed: {e}", flush=True)

        reminder = build_user_context_reminder()  # NOTE：构建提示信息，包含日期、用户自定义prompt等（项目级，用户级）
        if reminder:
            self.messages[-1]["content"] = reminder + "\n\n" + self.messages[-1]["content"]  # 这个信息会加到第一条用户信息的最前面  TODO：为什么？

        # 启动记忆预取（与第一次模型调用并行）
        await self._start_memory_prefetch_for_turn(userMessage, self.messages)  # 后台线程执行，同样是调用LLM判断哪个记忆对现在有帮助，

        # Tier 4: 在 turn 边界做 LLM 摘要压缩（只执行一次）
        self.messages = await self.before_agent.context_manager.maybe_compact(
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
            # self.messages = self.before_agent.prepare(
            #     self.messages, self.last_api_call_time,
            #     self.last_input_token_count, EFFECTIVE_WINDOW
            # )

            self.is_processing = True
            stream = await _with_retry_async(self.call_stream)
            self.last_api_call_time = time.time()
            messages, usage = await self.after_agent.process_stream(stream, self.is_processing)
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

            # 拦截 agent 工具调用：路由到 _execute_agent_tool()
            for msg in messages:
                if msg.get("role") == "assistant" and msg.get("tool_calls"):
                    for tc in msg["tool_calls"]:
                        if tc["function"]["name"] == "agent":
                            agent_input = json.loads(tc["function"]["arguments"])
                            agent_result = await self._execute_agent_tool(agent_input)
                            for i, m in enumerate(self.messages):
                                if m.get("role") == "tool" and m.get("tool_call_id") == tc["id"]:
                                    self.messages[i]["content"] = agent_result
                                    break

            # 拦截 MCP 工具调用：路由到 McpManager
            for msg in messages:
                if msg.get("role") == "assistant" and msg.get("tool_calls"):
                    for tc in msg["tool_calls"]:
                        name = tc["function"]["name"]
                        if self._mcp_manager.is_mcp_tool(name):
                            mcp_input = json.loads(tc["function"]["arguments"])
                            mcp_result = await self._mcp_manager.call_tool(name, mcp_input)
                            for i, m in enumerate(self.messages):
                                if m.get("role") == "tool" and m.get("tool_call_id") == tc["id"]:
                                    self.messages[i]["content"] = mcp_result
                                    break

            # 拦截 plan mode 工具调用：enter_plan_mode / exit_plan_mode
            plan_tool_name = None
            plan_tool_id = None
            for msg in messages:
                if msg.get("role") == "assistant" and msg.get("tool_calls"):
                    for tc in msg["tool_calls"]:
                        name = tc["function"]["name"]
                        if name in ("enter_plan_mode", "exit_plan_mode"):
                            plan_tool_name = name
                            plan_tool_id = tc["id"]
                            break
                if plan_tool_name:
                    break

            if plan_tool_name:
                plan_result = await self._execute_plan_mode_tool(plan_tool_name)
                # 替换 tool result 消息中的内容
                for i, msg in enumerate(self.messages):
                    if msg.get("role") == "tool" and msg.get("tool_call_id") == plan_tool_id:
                        self.messages[i]["content"] = plan_result
                        break

            if not self.after_agent.parser.tool_calls:
                break

    async def run_once(self, prompt: str) -> dict:
        """一次性执行：开启捕获 → chat() → 收集文本 → 返回结果和 token 消耗。"""
        self.messages = [{"role": "system", "content": self._base_system_prompt}]
        self.after_agent.printer.enable_capture()
        prev_in = self.total_input_tokens
        prev_out = self.total_output_tokens
        await self.chat(prompt)
        text = self.after_agent.printer.get_captured_text()
        self.after_agent.printer.disable_capture()
        return {
            "text": text,
            "tokens": {
                "input": self.total_input_tokens - prev_in,
                "output": self.total_output_tokens - prev_out,
            }
        }

    async def _execute_agent_tool(self, inp: dict) -> str:
        """执行 agent 工具：创建子 Agent 实例并调用 run_once()，汇总 token 消耗。"""
        from subagent import get_sub_agent_config
        agent_type = inp.get("type", "general")
        description = inp.get("description", "子 Agent 任务")
        prompt = inp.get("prompt", "")
        config = get_sub_agent_config(agent_type)
        print(f"\n  ┌─ Sub-agent [{agent_type}]: {description}")
        sub_agent = Agent(
            model_name=self.model_name,
            api_key=self.api_key,
            base_url=self.base_url,
            show_thinking=self.show_thinking,
            permission_mode="plan" if self.mode == "plan" else "bypassPermissions",
            custom_system_prompt=config["system_prompt"],
            custom_tools=config["tools"],
            is_sub_agent=True,
        )
        sub_agent.client = self.client
        try:
            result = await sub_agent.run_once(prompt)
            self.total_input_tokens += result["tokens"]["input"]
            self.total_output_tokens += result["tokens"]["output"]
            print(f"  └─ Sub-agent [{agent_type}] completed")
            return result["text"] or "(子 Agent 未产生输出)"
        except Exception as e:
            print(f"  └─ Sub-agent [{agent_type}] error: {e}")
            return f"子 Agent 错误: {e}"

    def history(self):
        return self.messages

    def load_history(self, messages):
        self.messages = messages

    def clear_history(self):
        self.messages = []

    async def compact(self):
        before = len(self.messages)
        self.messages = await self.before_agent.context_manager.maybe_compact(
            self.messages, self.client, self.model_name,
            self.last_input_token_count, EFFECTIVE_WINDOW
        )
        after = len(self.messages)
        if after < before:
            return f"Context compacted: {before} -> {after} messages"
        return "(no need to compact)"

    # ── Plan Mode ──────────────────────────────────────────────────────

    def set_mode(self, m: str) -> None:
        self.mode = m

    def set_plan_approval_fn(self, fn) -> None:
        self._plan_approval_fn = fn

    def clear_history_keep_system(self) -> None:
        system_msg = self.messages[0] if self.messages and self.messages[0].get("role") == "system" else None
        self.messages = [system_msg] if system_msg else []

    def toggle_plan_mode(self) -> str:
        if self.mode == "plan":
            self.mode = self._pre_plan_mode or "default"
            self._pre_plan_mode = None
            self._plan_file_path = None
            self.after_agent.permission_ctx.mode = self.mode
            self.after_agent.permission_ctx.plan_file_path = None
            if self._base_system_prompt and self.messages and self.messages[0].get("role") == "system":
                self.messages[0]["content"] = self._base_system_prompt
            print(f"  已退出计划模式 → {self.mode} 模式")
            return self.mode
        else:
            self._pre_plan_mode = self.mode
            self.mode = "plan"
            self._plan_file_path = self._generate_plan_file_path()
            self.after_agent.permission_ctx.mode = "plan"
            self.after_agent.permission_ctx.plan_file_path = self._plan_file_path
            if self.messages and self.messages[0].get("role") == "system":
                self._base_system_prompt = self.messages[0]["content"]
                self.messages[0]["content"] = self._base_system_prompt + build_plan_mode_prompt(self._plan_file_path)
            print(f"  已进入计划模式。计划文件: {self._plan_file_path}")
            return "plan"

    def _generate_plan_file_path(self) -> str:
        d = Path.home() / ".claude" / "plans"
        d.mkdir(parents=True, exist_ok=True)
        return str(d / f"plan-{self._session_id}.md")

    async def _execute_plan_mode_tool(self, name: str) -> str:
        if name == "enter_plan_mode":
            if self.mode == "plan":
                return "已经在计划模式中。"
            self._pre_plan_mode = self.mode
            self.mode = "plan"
            self._plan_file_path = self._generate_plan_file_path()
            self.after_agent.permission_ctx.mode = "plan"
            self.after_agent.permission_ctx.plan_file_path = self._plan_file_path
            if self.messages and self.messages[0].get("role") == "system":
                self._base_system_prompt = self.messages[0]["content"]
                self.messages[0]["content"] = self._base_system_prompt + build_plan_mode_prompt(self._plan_file_path)
            print(f"  已进入计划模式（只读）。计划文件: {self._plan_file_path}")
            return (
                f"已进入计划模式，当前为只读模式。\n\n"
                f"计划文件: {self._plan_file_path}\n"
                f"将你的计划写入此文件，这是你唯一可以编辑的文件。\n\n"
                f"计划完成后，调用 exit_plan_mode。"
            )

        if name == "exit_plan_mode":
            if self.mode != "plan":
                return "不在计划模式中。"
            plan_content = "(未找到计划文件)"
            if self._plan_file_path and Path(self._plan_file_path).exists():
                plan_content = Path(self._plan_file_path).read_text(encoding="utf-8")

            if self._plan_approval_fn:
                result = await self._plan_approval_fn(plan_content)
                choice = result.get("choice", "manual-execute")

                if choice == "keep-planning":
                    feedback = result.get("feedback") or "请修改计划。"
                    return (
                        f"用户拒绝了计划，需要继续规划。\n\n"
                        f"用户反馈: {feedback}\n\n"
                        f"请根据此反馈修改你的计划。"
                        f"完成后，再次调用 exit_plan_mode。"
                    )

                if choice in ("clear-and-execute", "execute"):
                    target_mode = "acceptEdits"
                else:
                    target_mode = self._pre_plan_mode or "default"

                self.mode = target_mode
                self._pre_plan_mode = None
                saved_plan_path = self._plan_file_path
                self._plan_file_path = None
                self.after_agent.permission_ctx.mode = target_mode
                self.after_agent.permission_ctx.plan_file_path = None
                if self._base_system_prompt and self.messages and self.messages[0].get("role") == "system":
                    self.messages[0]["content"] = self._base_system_prompt

                if choice == "clear-and-execute":
                    self.clear_history_keep_system()
                    self._context_cleared = True
                    print(f"  计划已批准。上下文已清空，以 {target_mode} 模式执行。")
                    return (
                        f"用户已批准计划。上下文已清空。"
                        f"权限模式: {target_mode}\n\n"
                        f"计划文件: {saved_plan_path}\n\n"
                        f"## 已批准的计划:\n{plan_content}\n\n"
                        f"开始执行实现。"
                    )

                print(f"  计划已批准。以 {target_mode} 模式执行。")
                return (
                    f"用户已批准计划。权限模式: {target_mode}\n\n"
                    f"## 已批准的计划:\n{plan_content}\n\n"
                    f"开始执行实现。"
                )

            # Fallback: 没有审批函数时直接退出
            self.mode = self._pre_plan_mode or "default"
            self._pre_plan_mode = None
            self._plan_file_path = None
            self.after_agent.permission_ctx.mode = self.mode
            self.after_agent.permission_ctx.plan_file_path = None
            if self._base_system_prompt and self.messages and self.messages[0].get("role") == "system":
                self.messages[0]["content"] = self._base_system_prompt
            print(f"  已退出计划模式。恢复为 {self.mode} 模式。")
            return (
                f"已退出计划模式。权限模式恢复为: {self.mode}\n\n"
                f"## 你的计划:\n{plan_content}"
            )

        return f"未知计划模式工具: {name}"

    async def close(self) -> None:
        """释放外部资源（MCP 子进程），确保干净退出。"""
        if self._mcp_initialized:
            await self._mcp_manager.disconnect_all()