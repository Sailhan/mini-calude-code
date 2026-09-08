import json
import os
import time
import uuid
from pathlib import Path

KEEP_RECENT = 4
SNIP_THRESHOLD = 10
MICROCOMPACT_IDLE_SEC = 5 * 60
PERSIST_THRESHOLD = 30 * 1024
SNIPPABLE_TOOLS = {"read_file", "grep_search", "list_files", "run_shell"}
SNIP_PLACEHOLDER = "[Content snipped - re-read if needed]"
KEEP_RECENT_RESULTS = 3


class ContextManager:
    def __init__(self):
        self.last_call_api_time = 0.0

    def try_compact(self):
        pass

    @staticmethod
    def persist_large_result(tool_name: str, result: str) -> str:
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
    def _build_tool_name_map(messages: list) -> dict:
        tool_name_map = {}
        for msg in messages:
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    tc_id = tc.get("id", "")
                    tc_name = tc.get("function", {}).get("name", "")
                    if tc_id and tc_name:
                        tool_name_map[tc_id] = tc_name
        return tool_name_map

    @staticmethod
    def _get_tool_args(messages: list, tool_call_id: str) -> dict:
        for msg in messages:
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    if tc.get("id") == tool_call_id:
                        try:
                            return json.loads(tc.get("function", {}).get("arguments", "{}"))
                        except json.JSONDecodeError:
                            return {}
        return {}

    @staticmethod
    def budget_tool_results(messages: list, last_input_token_count: int = 0,
                            effective_window: int = 111072) -> list:
        utilization = last_input_token_count / effective_window if effective_window else 0
        if utilization < 0.5:
            return messages

        budget = 15000 if utilization > 0.70 else 30000

        for msg in messages:
            if msg.get("role") == "tool" and isinstance(msg.get("content"), str) \
               and len(msg["content"]) > budget:
                keep = (budget - 80) // 2
                msg["content"] = (
                    msg["content"][:keep]
                    + f"\n\n[... budgeted: {len(msg['content']) - keep * 2} chars truncated ...]\n\n"
                    + msg["content"][-keep:]
                )

        return messages

    @staticmethod
    def snip_stale_results(messages: list, message_count_threshold: int = SNIP_THRESHOLD) -> list:
        non_system = [m for m in messages if m.get("role") != "system"]
        if len(non_system) < message_count_threshold:
            return messages

        tool_name_map = ContextManager._build_tool_name_map(messages)

        tool_entries = []
        for i, msg in enumerate(messages):
            if msg.get("role") != "tool":
                continue
            content = msg.get("content", "")
            if not isinstance(content, str) or content == SNIP_PLACEHOLDER:
                continue
            tc_id = msg.get("tool_call_id", "")
            tool_name = tool_name_map.get(tc_id, "")
            tool_entries.append({
                "index": i,
                "tool_call_id": tc_id,
                "tool_name": tool_name,
            })

        file_last_read = {}
        for entry in tool_entries:
            if entry["tool_name"] == "read_file":
                try:
                    args = ContextManager._get_tool_args(messages, entry["tool_call_id"])
                    fp = args.get("file_path", "")
                    if fp:
                        file_last_read[fp] = max(file_last_read.get(fp, -1), entry["index"])
                except Exception:
                    pass

        snip_indices = set()
        for entry in tool_entries:
            if entry["tool_name"] not in SNIPPABLE_TOOLS:
                continue
            if entry["tool_name"] == "read_file":
                try:
                    args = ContextManager._get_tool_args(messages, entry["tool_call_id"])
                    fp = args.get("file_path", "")
                    if fp and entry["index"] < file_last_read.get(fp, -1):
                        snip_indices.add(entry["index"])
                except Exception:
                    pass

        snip_candidates = [
            e for e in tool_entries
            if e["index"] not in snip_indices
            and e["tool_name"] in SNIPPABLE_TOOLS
        ]

        if len(snip_candidates) <= KEEP_RECENT_RESULTS:
            for idx in snip_indices:
                messages[idx]["content"] = SNIP_PLACEHOLDER
            return messages

        snip_candidates.sort(key=lambda e: e["index"])
        extra_count = len(snip_candidates) - KEEP_RECENT_RESULTS
        for i in range(extra_count):
            snip_indices.add(snip_candidates[i]["index"])

        for idx in snip_indices:
            messages[idx]["content"] = SNIP_PLACEHOLDER

        return messages

    @staticmethod
    def microcompact(messages: list, last_api_call_time: float) -> list:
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
                      last_input_token_count: int = 0,
                      effective_window: int = 111072,
                      keep_recent: int = KEEP_RECENT) -> list:
        if effective_window <= 0:
            return messages
        if last_input_token_count <= effective_window * 0.85:  #TODO：留存15%的上下文？
            return messages

        print(f"  Context window filling up ({last_input_token_count}/{effective_window} tokens), compacting...")

        system_msgs = [m for m in messages if m.get("role") == "system"]
        non_system = [m for m in messages if m.get("role") != "system"]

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