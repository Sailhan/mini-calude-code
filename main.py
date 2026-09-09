import sys
import signal
import random
import argparse
from agent import Agent
from session import save_session, load_session
from _01_AfterAgent.printer import Printer
from config import LLM_MODEL_NAME, API_KEY, BASE_URL
from skills import discover_skills, resolve_skill_prompt, get_skill_by_name


def parse_args(argv):
    """解析命令行参数"""
    parser = argparse.ArgumentParser(prog="mini-claude", add_help=False)
    parser.add_argument("prompt", nargs="*")
    parser.add_argument("--resume", action="store_true", help="恢复上次会话")
    parser.add_argument("--model", "-m", default=None, help="指定模型名称")
    parser.add_argument("--thinking", action="store_true", help="显示AI思考过程")
    parser.add_argument("--yolo", "-y", action="store_true", help="跳过所有确认（bypassPermissions 模式）")
    parser.add_argument("--plan", action="store_true", help="计划模式：只读，禁止编辑和 shell")
    parser.add_argument("--accept-edits", action="store_true", help="自动放行文件编辑，危险 shell 仍需确认")
    parser.add_argument("--dont-ask", action="store_true", help="需要确认的操作一律自动拒绝（CI 环境）")
    return parser.parse_args(argv)


def _resolve_permission_mode(args):
    """权限模式解析：yolo > plan > accept-edits > dont-ask > default"""
    if args.yolo:
        return "bypassPermissions"
    if args.plan:
        return "plan"
    if args.accept_edits:
        return "acceptEdits"
    if args.dont_ask:
        return "dontAsk"
    return "default"


def _is_retryable(error):
    status = getattr(error, 'status_code', None) or getattr(error, 'status', None)
    if status in (429, 503, 529):
        return True
    msg = str(error).lower()
    if any(kw in msg for kw in ['overloaded', 'econnreset', 'etimedout', 'connection']):
        return True
    return False


def _with_retry(fn, max_retries=3):
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as error:
            if attempt >= max_retries or not _is_retryable(error):
                raise
            delay = min(1000 * (2 ** attempt), 30000) / 1000 + random.random()
            reason = str(getattr(error, 'status_code', '')) or str(error)[:60]
            Printer().print_retry(attempt + 1, max_retries, reason)
            import time as _time
            _time.sleep(delay)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    args = parse_args(argv)

    model_name = args.model or LLM_MODEL_NAME
    show_thinking = args.thinking

    mode = _resolve_permission_mode(args)
    agent = Agent(model_name, API_KEY, BASE_URL, show_thinking, permission_mode=mode)
    if mode != "default":
        print(f"  权限模式: {mode}")

    if args.resume:
        saved = load_session()
        if saved:
            agent.load_history(saved)
            print(f"(已恢复 {len(saved)} 条消息)")

    one_shot = " ".join(args.prompt).strip()
    if one_shot:
        agent.chat(one_shot)
        save_session(agent.history())
        return

    Printer().print_welcome()

    sigint_count = 0

    def handle_sigint(sig, frame):
        nonlocal sigint_count
        if agent.is_processing:
            agent.is_processing = False
            print("\n  (已中断)")
            sigint_count = 0
        else:
            sigint_count += 1
            if sigint_count >= 2:
                print("\nBye!\n")
                sys.exit(0)
            print("\n  再按一次 Ctrl+C 退出。")
        Printer().print_user_prompt()

    signal.signal(signal.SIGINT, handle_sigint)

    while True:
        Printer().print_user_prompt()
        try:
            # 获取当前时间，然后修改“测试文件.txt”的内容，将内容修改为“{当前时间}，又一次修改完成！”
            line = input()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!\n")
            break
        
        inp = line.strip()
        sigint_count = 0
        
        if not inp:
            continue
        if inp in ("exit", "quit"):
            print("\nBye!\n")
            break
        
        if inp == "/clear":
            agent.clear_history()
            save_session(agent.history())
            print("  (历史已清除)")
            continue
        
        if inp == "/compact":
            result = agent.compact()
            if result:
                print(f"  {result}")
                save_session(agent.history())
            else:
                print("  (无需压缩)")
            continue
        
        if inp == "/memory":
            from memory import list_memories
            memories = list_memories()
            if not memories:
                print("  (尚未保存任何记忆)")
            else:
                print(f"  {len(memories)} 条记忆:")
                for m in memories:
                    print(f"    [{m.type}] {m.name} -- {m.description}")
            continue
        
        if inp == "/skills":
            skills = discover_skills()
            if not skills:
                print("  (未找到技能。请在 .claude/skills/<name>/SKILL.md 添加技能)")
            else:
                print(f"  {len(skills)} 个技能:")
                for s in skills:
                    tag = f"/{s.name}" if s.user_invocable else s.name
                    print(f"    {tag} ({s.source}) — {s.description}")
            continue
        
        # 技能调用: /<skill-name> [args]
        if inp.startswith("/"):
            space_idx = inp.find(" ")
            cmd_name = inp[1:space_idx] if space_idx > 0 else inp[1:]
            cmd_args = inp[space_idx + 1:] if space_idx > 0 else ""
            skill = get_skill_by_name(cmd_name)
            if skill and skill.user_invocable:
                print(f"  调用技能: {skill.name}")
                resolved = resolve_skill_prompt(skill, cmd_args)
                agent.chat(resolved)
                save_session(agent.history())
                continue
        
        if inp:
            agent.chat(inp)
            save_session(agent.history())
            # 每轮结束后自动显示用量
            pt = agent.total_input_tokens
            ct = agent.total_cache_read_tokens
            ot = agent.total_output_tokens
            total = pt + ct
            if total > 0:
                cost = (pt * 0.4 + ct * 0.04 + ot * 0.4) / 1_000_000
                hit_rate = f"{ct / total * 100:.0f}%"
                print(f"  Tokens: {pt:,} in + {ct:,} cached + {ot:,} out  |  "
                    f"Cache hit: {hit_rate}  |  ~${cost:.4f}")


if __name__ == "__main__":
    main()
    # 在名为“测试文件夹”的文件夹下创建名为“测试文件”的文件
    # 当前项目后续都需要推送到main分支。你可以把这个写入memory