import sys
"""
    是不是应该把 状态无关的函数从 Printer类里抽离出来？
    这样做有什么好处？
"""


TOOL_ICONS = {
    "read_file": "\U0001f4d6",
    "write_file": "\u270f\ufe0f",
    "edit_file": "\U0001f527",
    "list_files": "\U0001f4c1",
    "grep_search": "\U0001f50d",
    "run_shell": "\U0001f4bb",
    "web_fetch": "\U0001f310",
    "get_current_time": "\U0001f557",
}

SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

class Printer:
    """打印器，在控制台输出内容"""

    def __init__(self):
        self.printed_thinking_header = False
        self.printed_agent_header = False
        self.capture_mode = False
        self.capture_buffer = []

    def reset(self):
        self.printed_thinking_header = False
        self.printed_agent_header = False
        # 不重置 capture_mode 和 capture_buffer，它们由 enable_capture/disable_capture 显式管理

    def enable_capture(self):
        self.capture_mode = True
        self.capture_buffer = []

    def disable_capture(self):
        self.capture_mode = False

    def get_captured_text(self):
        return "".join(self.capture_buffer)

    def print_tool_result(self, tc_name, tc_args, result):
        if self.capture_mode:
            self.capture_buffer.append(f"\n  [工具结果] {tc_name}: {result[:200]}")
        icon = TOOL_ICONS.get(tc_name, "\U0001f527")
        print(f"\n  {icon}  {tc_name}")

        if tc_name in ("edit_file", "write_file") and not result.startswith("错误"):
           self._print_file_change_result(result)
           return
        max_len = 500
        truncated = result
        if len(result) > max_len:
            truncated = result[:max_len] + f"\n  ... ({len(result)} chars total)"
        lines = "\n".join("  " + l for l in truncated.split("\n"))
        print(lines)

    def print_welcome(self):
        print("\n  Mini Claude Code - 轻量编程助手")
        print("  输入你的需求，或输入 'exit' 退出。")
        print("  命令: /clear /memory /compact\n")

    def print_user_prompt(self):
        sys.stdout.write("\n> ")
        sys.stdout.flush()

    def print_assistant_text(self, text):
        if self.capture_mode:
            self.capture_buffer.append(text)
        sys.stdout.write(text)
        sys.stdout.flush()

    def print_think_text(self, text):
        if self.capture_mode:
            self.capture_buffer.append(text)
        if not self.printed_thinking_header:
            print("\n  思考中...")
        self.printed_thinking_header = True
        print(text, end="", flush=True)

    def print_agent_header(self):
        if self.capture_mode:
            self.capture_buffer.append("\n")
        if not self.printed_agent_header:
            if self.printed_thinking_header:
                print()
            print()
            self.printed_agent_header = True

    def print_tool_call(self, name, args):
        if self.capture_mode:
            self.capture_buffer.append(f"\n  [工具调用] {name}")
        icon = TOOL_ICONS.get(name, "\U0001f527")
        summary = self._get_tool_summary(name, args)
        if summary:
            print(f"\n  {icon} {name} {summary}")
        else:
            print(f"\n  {icon} {name}")


    # def print_tool_result(self, name, result):
    #     if name in ("edit_file", "write_file") and not result.startswith("Error"):
    #        self._print_file_change_result(result)
    #        return
    #     max_len = 500
    #     truncated = result
    #     if len(result) > max_len:
    #         truncated = result[:max_len] + f"\n  ... ({len(result)} chars total)"
    #     lines = "\n".join("  " + l for l in truncated.split("\n"))
    #     print(lines)


    def _print_file_change_result(self, result):
        lines = result.split("\n")
        print(f"  {lines[0]}")
        max_display = 40
        content_lines = lines[1:]
        display_lines = content_lines[:max_display]
        for line in display_lines:
            if not line.strip():
                continue
            if line.startswith("@@"):
                print(f"  {line}")
            elif line.startswith("- "):
                print(f"  {line}")
            elif line.startswith("+ "):
                print(f"  {line}")
            else:
                print(f"  {line}")
        if len(content_lines) > max_display:
            print(f"  ... ({len(content_lines) - max_display} 更多行)")


    def print_error(self, msg):
        if self.capture_mode:
            self.capture_buffer.append(f"\n  [错误] {msg}")
        print(f"\n  错误: {msg}")


    def print_divider(self):
        if self.capture_mode:
            return
        print(f"\n  {'─' * 50}")


    def print_info(self, msg):
        if self.capture_mode:
            self.capture_buffer.append(f"\n  [信息] {msg}")
        print(f"\n  ℹ {msg}")


    def print_confirmation(self, command):
        if self.capture_mode:
            self.capture_buffer.append(f"\n  [确认] {command}")
        print(f"\n  ⚠ 危险命令: {command}")


    def print_retry(self, attempt, max_retries, reason):
        if self.capture_mode:
            self.capture_buffer.append(f"\n  [重试] {attempt}/{max_retries}: {reason}")
        print(f"\n  ↻ 重试 {attempt}/{max_retries}: {reason}")


    def _get_tool_summary(self, name, args_str):
        """获取工具调用的摘要信息
        
        Args:
            name: 工具名称
            args_str: 工具参数（JSON 字符串）
        
        Returns:
            摘要字符串
        """
        import json
        try:
            inp = json.loads(args_str) if isinstance(args_str, str) else args_str
        except:
            return str(args_str)[:50]
        
        if not isinstance(inp, dict):
            return str(inp)[:50]
            
        if name == "read_file":
            return inp.get("file_path", "")
        if name == "write_file":
            return inp.get("file_path", "")
        if name == "edit_file":
            file_path = inp.get("file_path", "")
            old_preview = inp.get("old_string", "")[:30]
            return f"{file_path} ({old_preview}...)"
        if name == "list_files":
            return inp.get("pattern", "")
        if name == "grep_search":
            pattern = inp.get("pattern", "")
            path = inp.get("path", ".")
            return f'"{pattern}" in {path}'
        if name == "run_shell":
            cmd = inp.get("command", "")
            return cmd[:60] + "..." if len(cmd) > 60 else cmd
        if name == "web_fetch":
            url = inp.get("url", "")
            return url[:50] + "..." if len(url) > 50 else url
        if name == "get_current_time":
            return ""
        return str(inp)[:50]