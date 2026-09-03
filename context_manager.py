import os
import time
import uuid
from pathlib import Path

COMPACT_THRESHOLD = 10
KEEP_RECENT = 4
BUDGET_THRESHOLD = 8
BUDGET_HIGH = 12
BUDGET_LOW_CHARS = 30000
BUDGET_HIGH_CHARS = 15000
SNIP_THRESHOLD = 10
MICROCOMPACT_IDLE_SEC = 5 * 60
PERSIST_THRESHOLD = 30 * 1024
SNIPPABLE_TOOLS = {"read_file", "grep_search", "list_files", "run_shell"}
SNIP_PLACEHOLDER = "[Content snipped - re-read if needed]"
KEEP_RECENT_RESULTS = 3


class ContextManager:
    def __init__(self):
        self.last_call_api_time = 0.0  # 记录上一次调用API的时间

    def try_compact(self):
        pass

    @staticmethod
    def persist_large_result(tool_name: str, result: str) -> str:
        """当工具调用返回的结果过大，超过阈值，将完整结果保存在磁盘。只返回前200行信息。"""
        if len(result.encode("utf-8")) <= PERSIST_THRESHOLD:
            return result

        d = Path.home() / ".mini-claude" / "tool-results"
        d.mkdir(parents=True, exist_ok=True)

        filename = f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}-{tool_name}.txt"
        filepath = d / filename
        filepath.write_text(result, encoding="utf-8")

        lines = result.split("\n")
        preview = "\n".join(lines[:200])
        size_kb = len(result.encode("utf-8")) / 1024

        return (
            f"[Result too large ({size_kb:.1f} KB, {len(lines)} lines). "
            f"Full output saved to {filepath}. "
            f"You can use read_file to see the full result.]\n\n"
            f"Preview (first 200 lines):\n{preview}"
        )

    @staticmethod
    def budget_tool_results(messages: list, message_count_threshold: int = BUDGET_THRESHOLD) -> list:
        """
            当非系统消息超过阈值，处理工具调用结果，确保不超过某个字符数。
            当前（非系统）消息数量小于message_count_threshold（BUDGET_THRESHOLD，8条），直接返回原始消息。
            非系统消息数量大于等于BUDGET_HIGH时，每个tool结果的字符数不超过BUDGET_HIGH_CHARS。
            否则，每个tool结果的字符数不超过BUDGET_LOW_CHARS。
            TODO：这个low和high应该这样决定吗？
            如果超过了budget，只取前一部分和后一部分，中间部分省略。
        """
        # TODO：这个函数是干什么的？确保工具调用的结果不超过某个字符数？但是没有保存完整的结果是不是？
        non_system = [m for m in messages if m.get("role") != "system"]
        if len(non_system) < message_count_threshold:
            return messages

        budget = BUDGET_HIGH_CHARS if len(non_system) >= BUDGET_HIGH else BUDGET_LOW_CHARS

        for msg in messages:
            if msg.get("role") == "tool" and isinstance(msg.get("content"), str) and len(msg["content"]) > budget:
                keep = (budget - 80) // 2
                msg["content"] = (
                    msg["content"][:keep]
                    + f"\n\n[... budgeted: {len(msg['content']) - keep * 2} chars truncated ...]\n\n"
                    + msg["content"][-keep:]
                )

        return messages

    @staticmethod
    def snip_stale_results(messages: list, message_count_threshold: int = SNIP_THRESHOLD) -> list:
        """
            当非系统消息数量超过阈值，将最前面的tool的调用结果设置为SNIP_PLACEHOLDER
            始终会保留最后KEEP_RECENT_RESULTS个tool的调用结果。
        """
        non_system = [m for m in messages if m.get("role") != "system"]
        if len(non_system) < message_count_threshold:
            return messages

        tool_indices = [
            i for i, msg in enumerate(messages)
            if msg.get("role") == "tool"
            and isinstance(msg.get("content"), str)
            and msg["content"] != SNIP_PLACEHOLDER
        ]

        if len(tool_indices) <= KEEP_RECENT_RESULTS:
            return messages

        snip_count = len(tool_indices) - KEEP_RECENT_RESULTS
        for i in range(snip_count):
            messages[tool_indices[i]]["content"] = SNIP_PLACEHOLDER

        return messages

    @staticmethod
    def microcompact(messages: list, last_api_call_time: float) -> list:
        """
            上次调用API对话后，如果超过 MICROCOMPACT_IDLE_SEC 时间没有调用
            将所有tool的调用结果设置为 [Old result cleared]
            只保留最近 KEEP_RECENT_RESULTS 个 tool 的调用结果。
        """
        #TODO：比如上上一次调用工具是10分钟前，上一次（刚刚）调用工具是刚刚。然后也会进入这个函数
        # 处理工具调用的content。即刚刚调用的工具，content会被清空。
        if not last_api_call_time or (time.time() - last_api_call_time) < MICROCOMPACT_IDLE_SEC:
            return messages

        tool_indices = [
            i for i, msg in enumerate(messages)
            if msg.get("role") == "tool"
            and isinstance(msg.get("content"), str)
            and msg["content"] not in (SNIP_PLACEHOLDER, "[Old result cleared]")
        ]

        clear_count = len(tool_indices) - KEEP_RECENT_RESULTS
        for i in range(max(0, clear_count)):
            messages[tool_indices[i]]["content"] = "[Old result cleared]"

        return messages

    @staticmethod
    def maybe_compact(messages: list, client, model_name: str,
                      threshold: int = COMPACT_THRESHOLD,
                      keep_recent: int = KEEP_RECENT) -> list:
        """
            当非系统消息数量超过阈值 COMPACT_THRESHOLD，保留最近 keep_recent 个消息，其余压缩
            需要调用一次llm进行压缩
        """
        system_msgs = [m for m in messages if m.get("role") == "system"]
        non_system = [m for m in messages if m.get("role") != "system"]

        if len(non_system) <= threshold:
            return messages

        older = non_system[:-keep_recent]
        recent = non_system[-keep_recent:]

        transcript_lines = []
        for m in older:
            role = m.get("role", "unknown")
            content = m.get("content", "")
            if isinstance(content, str):
                preview = content[:200]
            else:
                preview = "[tool call / result]"
            transcript_lines.append(f"{role}: {preview}")
        transcript = "\n".join(transcript_lines)

        try:
            summary_resp = client.chat.completions.create(
                model=model_name,
                max_tokens=1024,
                messages=[
                    {"role": "system", "content": "Summarize the conversation so far in a few sentences, keeping key facts."},
                    {"role": "user", "content": transcript},
                ],
            )
            summary = summary_resp.choices[0].message.content or ""
        except Exception:
            summary = "(summary unavailable)"

        print(f"  (compacted {len(older)} messages into a summary)")

        return system_msgs + [
            {"role": "user", "content": f"[Summary of earlier conversation]\n{summary}"},
            {"role": "assistant", "content": "Understood. I have the context from our previous conversation. How can I continue helping?"},
        ] + recent