import asyncio
import json
import re
import threading
from pathlib import Path

# A permission gate in front of every tool call: deny rules, permission modes,
# built-in dangerous-command detection, and a session whitelist. The agent asks
# the user before running anything risky; denied calls never run and the denial
# is returned to the model as a tool result.

PermissionMode = str  # "default" | "plan" | "acceptEdits" | "bypassPermissions" | "dontAsk"

READ_TOOLS = {"read_file", "list_files", "grep_search", "web_fetch", "get_current_time"}
EDIT_TOOLS = {"write_file", "edit_file"}

# 16 patterns covering the most common destructive commands: 10 Unix
# (case-sensitive) + 6 Windows cmd/PowerShell (case-insensitive, since Windows
# commands ignore case).
DANGEROUS_PATTERNS = [
    re.compile(r"\brm\s"),
    re.compile(r"\bgit\s+(push|reset|clean|checkout\s+\.)"),
    re.compile(r"\bsudo\b"),
    re.compile(r"\bmkfs\b"),
    re.compile(r"\bdd\s"),
    re.compile(r">\s*/dev/"),
    re.compile(r"\bkill\b"),
    re.compile(r"\bpkill\b"),
    re.compile(r"\breboot\b"),
    re.compile(r"\bshutdown\b"),
    re.compile(r"\bdel\s", re.IGNORECASE),
    re.compile(r"\brmdir\s", re.IGNORECASE),
    re.compile(r"\bformat\s", re.IGNORECASE),
    re.compile(r"\btaskkill\s", re.IGNORECASE),
    re.compile(r"\bRemove-Item\s", re.IGNORECASE),
    re.compile(r"\bStop-Process\s", re.IGNORECASE),
]


def is_dangerous(command: str) -> bool:
    return any(p.search(command) for p in DANGEROUS_PATTERNS)


# ── Rule system ────────────────────────────────────────────────────────────
# Rules live in ~/.claude/settings.json (user-level) and .claude/settings.json
# (project-level); both files' allow/deny arrays are merged, not overridden.


def _parse_rule(rule: str) -> dict:
    """'run_shell(npm test*)' -> {tool, pattern}; bare 'read_file' -> pattern None."""
    m = re.match(r"^([a-z_]+)\((.+)\)$", rule)
    if m:
        return {"tool": m.group(1), "pattern": m.group(2)}
    return {"tool": rule, "pattern": None}


def _load_settings(file_path: Path):
    if not file_path.exists():
        return None
    try:
        return json.loads(file_path.read_text(encoding="utf-8"))
    except Exception:
        return None


_cached_rules: dict | None = None


def load_permission_rules() -> dict:
    global _cached_rules
    if _cached_rules is not None:
        return _cached_rules

    allow: list[dict] = []
    deny: list[dict] = []

    user_settings = _load_settings(Path.home() / ".claude" / "settings.json")
    project_settings = _load_settings(Path.cwd() / ".claude" / "settings.json")

    for settings in (user_settings, project_settings):
        if not settings or "permissions" not in settings:
            continue
        perms = settings["permissions"]
        for r in perms.get("allow", []):
            allow.append(_parse_rule(r))
        for r in perms.get("deny", []):
            deny.append(_parse_rule(r))

    _cached_rules = {"allow": allow, "deny": deny}
    return _cached_rules


def reset_permission_cache() -> None:
    global _cached_rules
    _cached_rules = None


def _matches_rule(rule: dict, tool_name: str, inp: dict) -> bool:
    if rule["tool"] != tool_name:
        return False
    if rule["pattern"] is None:
        return True

    value = ""
    if tool_name == "run_shell":
        value = inp.get("command", "")
    elif "file_path" in inp:
        value = inp["file_path"]
    else:
        return True

    pattern = rule["pattern"]
    if pattern.endswith("*"):
        return value.startswith(pattern[:-1])
    return value == pattern


def _check_permission_rules(tool_name: str, inp: dict) -> str | None:
    """Three-state result: "allow" / "deny" / None (no opinion). Deny is checked
    first so 'allow: [run_shell]' can still be tightened by a deny rule."""
    rules = load_permission_rules()

    for rule in rules["deny"]:
        if _matches_rule(rule, tool_name, inp):
            return "deny"
    for rule in rules["allow"]:
        if _matches_rule(rule, tool_name, inp):
            return "allow"
    return None


# ── Session-scoped permission state ────────────────────────────────────────


class PermissionContext:
    """Permission state owned by AfterAgent for one session.

    Built-in confirm_fn uses input() for CLI interaction. The whitelist
    check -> prompt -> add is atomic: tools run on pool threads, and two
    identical confirmations racing must prompt exactly once."""

    def __init__(self, mode: str = "default", plan_file_path: str | None = None):
        self.mode = mode
        self.plan_file_path = plan_file_path
        self.confirmed: set[str] = set()
        self._lock = asyncio.Lock()
        self.confirm_fn = self._default_confirm

    async def _default_confirm(self, message: str) -> bool:
        try:
            import sys
            print(f"  允许? ({message}) (y/n): ", end="", flush=True)
            answer = await asyncio.to_thread(sys.stdin.readline)
            return answer.strip().lower().startswith("y")
        except EOFError:
            return False

    async def check_permission(self, tool_name: str, inp: dict) -> dict:
        """Returns {"action": "allow"|"deny"|"confirm", "message": ...}

        Priority: deny rules (bind even under --yolo) > plan read-only contract >
        bypassPermissions > allow rules > read tools > acceptEdits > built-in
        dangerous detection > default allow."""
        # Deny rules always win — even bypassPermissions is constrained by them.
        # 加载本地的规则
        rule_result = _check_permission_rules(tool_name, inp)
        if rule_result == "deny":
            return {"action": "deny", "message": f"权限规则拒绝: {tool_name}"}

        # Plan mode tools: always allow (handled in agent.py)
        if tool_name in ("enter_plan_mode", "exit_plan_mode"):
            return {"action": "allow"}

        # Plan mode is read-only: only the plan file itself is writable, shell blocked.
        # 如果是计划模式，禁止修改文件，即EDIT_TOOLS里记录的操作
        if self.mode == "plan":
            if tool_name in EDIT_TOOLS:
                file_path = inp.get("file_path") or inp.get("path")
                if self.plan_file_path and file_path == self.plan_file_path:
                    return {"action": "allow"}
                return {"action": "deny", "message": f"计划模式禁止: {tool_name}"}
            if tool_name == "run_shell":
                return {"action": "deny", "message": "计划模式禁止 Shell 命令"}

        if self.mode == "bypassPermissions":
            return {"action": "allow"}

        if rule_result == "allow":
            return {"action": "allow"}

        # Read tools are always safe.
        if tool_name in READ_TOOLS:
            return {"action": "allow"}

        if self.mode == "acceptEdits" and tool_name in EDIT_TOOLS:
            return {"action": "allow"}

        # Built-in dangerous heuristics: dangerous shell, or creating/editing a
        # file that doesn't exist yet.
        needs_confirm = False
        confirm_message = ""

        if tool_name == "run_shell" and is_dangerous(str(inp.get("command", ""))):
            needs_confirm = True
            confirm_message = inp.get("command", "")
        elif tool_name == "write_file" and not Path(inp.get("file_path", "")).exists():
            needs_confirm = True
            confirm_message = f"写入新文件: {inp.get('file_path', '')}"
        elif tool_name == "edit_file" and not Path(inp.get("file_path", "")).exists():
            needs_confirm = True
            confirm_message = f"编辑不存在的文件: {inp.get('file_path', '')}"

        if needs_confirm:
            if self.mode == "dontAsk":
                return {"action": "deny", "message": f"自动拒绝 (dontAsk 模式): {confirm_message}"}
            return {"action": "confirm", "message": confirm_message}

        return {"action": "allow"}

    async def should_ask(self, message: str) -> bool:
        """Whitelist probe for deciding whether to print the warning. Advisory
        only — the real decision happens atomically in confirm()."""
        async with self._lock:
            return message not in self.confirmed

    async def confirm(self, message: str) -> bool:
        """Atomic whitelist-check -> prompt -> add. Returns True if the action
        may run (already whitelisted, or user just approved)."""
        async with self._lock:
            if message in self.confirmed:
                return True
            if self.confirm_fn is None:
                return False
            ok = bool(await self.confirm_fn(message))
            if ok:
                self.confirmed.add(message)
            return ok