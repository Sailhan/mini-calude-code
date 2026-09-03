"""第六章权限系统的单元测试（不调 API）。

运行方式：
    python tests/test_permissions.py
也兼容 pytest（函数名以 test_ 开头）。
"""
import json
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

import permissions
from permissions import (
    check_permission,
    is_dangerous,
    load_permission_rules,
    reset_permission_cache,
    PermissionContext,
)
from _01_AfterAgent.tool_executor import ToolExecutor

# ── 规则缓存控制 ─────────────────────────────────────────────────────────────
# check_permission 依赖模块级规则缓存，测试之间必须显式控制，避免串味。
# 真实加载路径（settings.json 合并）在 test_settings_files_merge 单独验证。


def _set_rules(allow=None, deny=None):
    """直接把规则写入缓存（与 load_permission_rules 的产出同构）。"""
    reset_permission_cache()
    permissions._cached_rules = {
        "allow": [permissions._parse_rule(r) for r in (allow or [])],
        "deny": [permissions._parse_rule(r) for r in (deny or [])],
    }


# ── 1. is_dangerous ─────────────────────────────────────────────────────────

DANGEROUS_EXAMPLES = [
    "rm -rf /tmp/x",              # rm
    "git push origin main",       # git push
    "git reset --hard HEAD~1",    # git reset --hard
    "git clean -fd",              # git clean
    "git checkout .",             # git checkout .
    "sudo apt install vim",       # sudo
    "mkfs.ext4 /dev/sdb",         # mkfs
    "dd if=/dev/zero of=/dev/sda",  # dd
    "> /dev/null",                # redirect to /dev/
    "kill 1234",                  # kill
    "pkill python",               # pkill
    "reboot",                     # reboot
    "shutdown /s",                # shutdown
    "del test.txt",               # Windows del
    "RMDIR /s /q temp",           # Windows rmdir (case-insensitive)
    "format d:",                  # Windows format
    "taskkill /F /IM python.exe",  # Windows taskkill
    "Remove-Item -Recurse build",  # PowerShell Remove-Item
    "Stop-Process -Name python",   # PowerShell Stop-Process
]

SAFE_EXAMPLES = [
    "npm test",
    "git status",
    "echo hello",
    "pytest tests/",
]


def test_is_dangerous_positives():
    for cmd in DANGEROUS_EXAMPLES:
        assert is_dangerous(cmd), f"should be dangerous: {cmd!r}"


def test_is_dangerous_negatives():
    for cmd in SAFE_EXAMPLES:
        assert not is_dangerous(cmd), f"should be safe: {cmd!r}"


# ── 2/3. check_permission：默认模式 + 模式矩阵 ───────────────────────────────

def test_read_tools_always_allowed():
    _set_rules()
    for tool in ("read_file", "list_files", "grep_search", "web_fetch", "get_current_time"):
        assert check_permission(tool, {})["action"] == "allow", tool


def test_safe_shell_allowed_by_default():
    _set_rules()
    assert check_permission("run_shell", {"command": "npm test"})["action"] == "allow"


def test_dangerous_shell_confirms():
    _set_rules()
    perm = check_permission("run_shell", {"command": "rm -rf x"})
    assert perm == {"action": "confirm", "message": "rm -rf x"}


def test_write_new_file_confirms(tmp_path):
    _set_rules()
    p = str(tmp_path / "new.txt")
    perm = check_permission("write_file", {"file_path": p, "content": "x"})
    assert perm == {"action": "confirm", "message": f"write new file: {p}"}


def test_write_existing_file_allowed(tmp_path):
    _set_rules()
    p = tmp_path / "exists.txt"
    p.write_text("hi")
    assert check_permission("write_file", {"file_path": str(p)})["action"] == "allow"


def test_edit_nonexistent_file_confirms(tmp_path):
    _set_rules()
    p = str(tmp_path / "nope.txt")
    assert check_permission("edit_file", {"file_path": p})["action"] == "confirm"


def test_dont_ask_auto_denies():
    _set_rules()
    perm = check_permission("run_shell", {"command": "rm -rf x"}, mode="dontAsk")
    assert perm["action"] == "deny" and perm["message"].startswith("Auto-denied (dontAsk mode):")
    # dontAsk 下安全命令照常执行
    assert check_permission("run_shell", {"command": "npm test"}, mode="dontAsk")["action"] == "allow"


def test_accept_edits_allows_new_files_but_not_dangerous_shell(tmp_path):
    _set_rules()
    p = str(tmp_path / "new.txt")
    assert check_permission("write_file", {"file_path": p}, mode="acceptEdits")["action"] == "allow"
    assert check_permission("run_shell", {"command": "rm -rf x"}, mode="acceptEdits")["action"] == "confirm"


def test_bypass_allows_dangerous():
    _set_rules()
    assert check_permission("run_shell", {"command": "rm -rf x"}, mode="bypassPermissions")["action"] == "allow"


def test_plan_mode_read_only():
    _set_rules()
    assert check_permission("read_file", {"file_path": "x"}, mode="plan")["action"] == "allow"
    assert check_permission("write_file", {"file_path": "x"}, mode="plan")["action"] == "deny"
    assert check_permission("run_shell", {"command": "echo hi"}, mode="plan")["action"] == "deny"
    # plan 模式下唯一可写的是 plan 文件本身
    assert check_permission("write_file", {"file_path": "plan.md"}, mode="plan",
                            plan_file_path="plan.md")["action"] == "allow"


def test_non_string_command_does_not_crash():
    _set_rules()
    assert check_permission("run_shell", {"command": 123})["action"] == "allow"


# ── 4. 规则系统 ──────────────────────────────────────────────────────────────

def test_parse_rule():
    assert permissions._parse_rule("run_shell(npm test*)") == {"tool": "run_shell", "pattern": "npm test*"}
    assert permissions._parse_rule("read_file") == {"tool": "read_file", "pattern": None}


def test_deny_beats_allow_and_bypass():
    _set_rules(allow=["run_shell"], deny=["run_shell(rm *)"])
    perm = check_permission("run_shell", {"command": "rm -rf x"})
    assert perm["action"] == "deny"
    # 连 --yolo 也拦得住
    perm = check_permission("run_shell", {"command": "rm -rf x"}, mode="bypassPermissions")
    assert perm["action"] == "deny"
    # deny 规则之外的命令不受影响
    assert check_permission("run_shell", {"command": "npm test"})["action"] == "allow"


def test_allow_prefix_rule():
    _set_rules(allow=["run_shell(npm test*)"])
    assert check_permission("run_shell", {"command": "npm test --watch"})["action"] == "allow"
    # npm install 不匹配前缀规则也不是危险命令 -> 默认 allow
    assert check_permission("run_shell", {"command": "npm install"})["action"] == "allow"


def test_bare_rule_matches_all_calls():
    _set_rules(deny=["read_file"])
    assert check_permission("read_file", {"file_path": "a.py"})["action"] == "deny"


def test_settings_files_merge(tmp_path):
    user = tmp_path / "user"
    project = tmp_path / "project"
    (user / ".claude").mkdir(parents=True)
    (project / ".claude").mkdir(parents=True)
    (user / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"allow": ["read_file"], "deny": ["run_shell(git push*)"]}}))
    (project / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"allow": ["run_shell(npm test*)"]}}))

    with mock.patch.object(permissions.Path, "home", return_value=user), \
         mock.patch.object(permissions.Path, "cwd", return_value=project):
        reset_permission_cache()
        rules = load_permission_rules()
        assert len(rules["allow"]) == 2   # 用户级 + 项目级合并
        assert len(rules["deny"]) == 1
        # 缓存生效：改文件后不重读
        (user / ".claude" / "settings.json").write_text(json.dumps({}))
        assert len(load_permission_rules()["allow"]) == 2
        reset_permission_cache()
        assert len(load_permission_rules()["allow"]) == 1

    _set_rules()   # 还原，避免串味


# ── 5. PermissionContext 原子性（关键线程安全测试）──────────────────────────

def test_context_confirm_atomic_under_concurrency():
    calls = []
    lock = threading.Lock()

    def counting_confirm_fn(msg):
        with lock:
            calls.append(msg)
        return True

    ctx = PermissionContext(confirm_fn=counting_confirm_fn)
    results = [None] * 10
    threads = [threading.Thread(target=lambda i=i: results.__setitem__(i, ctx.confirm("rm -rf x")))
               for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(calls) == 1, f"confirm_fn should be called exactly once, got {len(calls)}"
    assert all(results), "all racing threads should get True"

    # 第二轮：白名单命中，不再询问
    ctx.confirm("rm -rf x")
    assert len(calls) == 1


def test_context_without_confirm_fn_auto_denies():
    ctx = PermissionContext(confirm_fn=None)
    assert ctx.confirm("rm -rf x") is False


# ── 6. ToolExecutor 闸门（stub router，不调 API）─────────────────────────────

def _stub_router():
    calls = []

    def router(dest, func, *args, **kwargs):
        calls.append((dest, func, args))
    return router, calls


def test_executor_denies_dangerous_shell():
    _set_rules()
    router, calls = _stub_router()
    executor = ToolExecutor(router)
    executor.permission_ctx = PermissionContext(confirm_fn=lambda msg: False)

    tc = {"id": "1", "function_name": "run_shell", "function_args": json.dumps({"command": "rm -rf x"})}
    with mock.patch("tool_executor.execute_tool") as mock_exec:
        result = executor.execute_single(tc)

    assert result == "User denied this action."
    mock_exec.assert_not_called()
    # 确认警告打印了
    assert any(func == "print_confirmation" for _, func, _ in calls)


def test_executor_deny_rule_blocks_without_prompt():
    _set_rules(deny=["run_shell"])
    router, calls = _stub_router()
    executor = ToolExecutor(router)
    executor.permission_ctx = PermissionContext(confirm_fn=lambda msg: True)

    tc = {"id": "2", "function_name": "run_shell", "function_args": json.dumps({"command": "echo hello"})}
    with mock.patch("tool_executor.execute_tool") as mock_exec:
        result = executor.execute_single(tc)

    assert result == "Action denied: Denied by permission rule for run_shell"
    mock_exec.assert_not_called()
    assert any(func == "print_info" for _, func, _ in calls)
    # deny 规则不弹确认框
    assert not any(func == "print_confirmation" for _, func, _ in calls)


def test_executor_confirmed_write_really_writes(tmp_path):
    _set_rules()
    router, _ = _stub_router()
    executor = ToolExecutor(router)
    executor.permission_ctx = PermissionContext(confirm_fn=lambda msg: True)

    p = tmp_path / "created.txt"
    tc = {"id": "3", "function_name": "write_file",
          "function_args": json.dumps({"file_path": str(p), "content": "hello permission"})}
    result = executor.execute_single(tc)
    assert result.startswith("Successfully wrote to"), result
    assert p.read_text(encoding="utf-8") == "hello permission"
    # 白名单：同一个新文件第二次不再询问
    assert executor.permission_ctx.confirm(f"write new file: {p}") is True


def test_executor_without_ctx_auto_denies():
    _set_rules()
    router, _ = _stub_router()
    executor = ToolExecutor(router)   # permission_ctx 为 None（web 等无交互环境）
    tc = {"id": "4", "function_name": "run_shell", "function_args": json.dumps({"command": "rm -rf x"})}
    with mock.patch("tool_executor.execute_tool") as mock_exec:
        result = executor.execute_single(tc)
    assert result == "User denied this action."
    mock_exec.assert_not_called()


# ── 运行器 ───────────────────────────────────────────────────────────────────

def _run_all():
    import inspect
    import traceback
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    passed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, fn in tests:
            try:
                params = inspect.signature(fn).parameters
                fn(tmp_path=Path(tmp)) if "tmp_path" in params else fn()
                print(f"  [PASS] {name}")
                passed += 1
            except Exception:
                print(f"  [FAIL] {name}")
                traceback.print_exc()
    print(f"\n{passed}/{len(tests)} tests passed")
    reset_permission_cache()
    return passed == len(tests)


if __name__ == "__main__":
    sys.exit(0 if _run_all() else 1)