import asyncio
from datetime import datetime
import html
import os
from pathlib import Path
import re
import socket
import subprocess
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import chardet

from pydantic import FilePath
from skills import execute_skill


def detect_file_encoding(file_path: str) -> str:
    """检测文件编码，返回编码名称

    Args:
        file_path (str): 文件路径

    Returns:
        str: 编码名称，如 'utf-8', 'gbk', 'gb2312' 等
    """
    try:
        with open(file_path, "rb") as f:
            raw_data = f.read(10240)  # 读取前10KB用于检测
            if not raw_data:
                return "utf-8"
            result = chardet.detect(raw_data)
            encoding = result.get("encoding", "utf-8")
            confidence = result.get("confidence", 0)
            
            if confidence < 0.5:
                return "utf-8"
            
            encoding = encoding.lower()
            if encoding in ["gb2312", "gbk"]:
                return "gbk"
            elif encoding == "ascii":
                return "utf-8"
            else:
                return encoding or "utf-8"
    except Exception:
        return "utf-8"


async def _agent_placeholder(**kwargs):
    return "[agent-tool-placeholder]"


async def execute_tool(name: str, inp: dict) -> str:
    from context_manager import ContextManager

    handlers = {
        "read_file": read_file,
        "write_file": write_file,
        "edit_file": edit_file,
        "list_files": list_files,
        "grep_search": grep_search,
        "run_shell": run_shell,
        "web_fetch": web_fetch,
        "get_current_time": get_current_time,
        "load_skill": load_skill_handler,
        "agent": _agent_placeholder,
        "enter_plan_mode": _enter_plan_mode,
        "exit_plan_mode": _exit_plan_mode,
    }
    handler = handlers.get(name)
    if not handler:
        return f"未知工具: {name}"
    result = await handler(**inp)
    return result
    result = ContextManager.persist_large_result(name, result)
    return truncate_result(result)  # TODO：这里截断了，不是没办法获得完整结果？
    

MAX_RESULT_CHARS = 50000

def truncate_result(result: str) -> str:
    """将过长的工具执行结果截断，保留开头和结尾

    Args:
        result (str): _description_

    Returns:
        str: _description_
    """
    if len(result) <= MAX_RESULT_CHARS:
        return result
    keep_each = (MAX_RESULT_CHARS - 60) // 2
    return (
        result[:keep_each]
        + f"\n\n[... 已截断 {len(result) - keep_each * 2} 字符 ...]\n\n"
        + result[-keep_each:]
    )




tool_definitions = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "调用已注册的技能。可用技能列表见系统提示中的'可用技能'部分。当用户请求与某个技能匹配时，使用此工具获取该技能的详细执行指令。返回的 prompt 请在接下来的回合中执行。",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_name": {"type": "string", "description": "要调用的技能名称"},
                    "args": {"type": "string", "description": "传递给技能的可选参数"},
                },
                "required": ["skill_name"],
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取文件内容，返回带行号的文件文本",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "要读取的文件的完整路径"}
                },
                "required": ["file_path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "将内容写入文件。如果文件不存在就创建它；如果文件存在就覆盖它。",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "要写入的文件的路径"},
                    "content": {"type": "string", "description": "要写入文件的内容"}
                },
                "required": ["file_path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "替换文件中的精确字符串为新内容。旧字符串必须完全匹配且唯一。",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "要编辑的文件路径"},
                    "old_string": {"type": "string", "description": "要查找的精确字符串"},
                    "new_string": {"type": "string", "description": "用于替换的新字符串"}
                },
                "required": ["file_path", "old_string", "new_string"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "列出匹配glob模式的文件和目录（目录末尾会添加路径分隔符 \\ 或 / 来区分）。例如 \"**/*.py\" 只匹配文件，\"**/测试文件夹\" 同时匹配文件和目录。",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "用于匹配文件的glob模式"},
                    "path": {"type": "string", "description": "基础目录。默认为当前工作目录。"}
                },
                "required": ["pattern"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "grep_search",
            "description": "在文件中搜索正则表达式模式。返回匹配的行及其路径和行号。",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "要搜索的正则表达式模式"},
                    "path": {"type": "string", "description": "要搜索的目录或文件。默认为当前工作目录。"}
                },
                "required": ["pattern"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
        "description": "执行Windows CMD命令并返回输出结果。用于运行测试、git操作、安装包等。",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "要执行的~命令"}
            },
            "required": ["command"]
        }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "获取URL内容并以文本形式返回。对于HTML页面，会去除标签。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "要获取的URL地址"},
                    "max_length": {"type": "integer", "description": "最大内容长度（默认50000）"},
                },
                "required": ["url"],
           }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "获取当前时间，格式为 'YYYY-MM-DD HH:MM:SS'",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "enter_plan_mode",
            "description": "进入计划模式，切换到只读规划阶段。在此模式下，只能读取文件和写入计划文件。当需要先探索代码库、设计方案再动手修改时使用此工具。",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "exit_plan_mode",
            "description": "退出计划模式。完成计划编写后调用此工具，用户将审查并批准计划，然后你再继续执行实现。",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "agent",
            "description": "启动一个子 Agent 来独立处理任务。子 Agent 有独立的上下文，完成后返回结果。类型: 'explore' (只读快速搜索), 'plan' (只读结构化规划), 'general' (完整工具集)。",
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {"type": "string", "description": "子 Agent 任务的简短描述（3-5个词）"},
                    "prompt": {"type": "string", "description": "子 Agent 的详细任务指令"},
                    "type": {"type": "string", "enum": ["explore", "plan", "general"], "description": "Agent 类型，默认: general"},
                },
                "required": ["description", "prompt"],
            }
        }
    },
]

async def get_current_time(**kwargs) -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


async def load_skill_handler(skill_name: str, args: str = "") -> str:
    result = execute_skill(skill_name, args)
    if not result:
        return f"未知技能: {skill_name}"
    return f'[技能 "{skill_name}" 已激活]\n\n{result["prompt"]}'


async def _enter_plan_mode(**kwargs) -> str:
    return "已进入计划模式（只读）。"


async def _exit_plan_mode(**kwargs) -> str:
    return "已退出计划模式。"


async def read_file(file_path):
    try:
        def _read():
            encoding = detect_file_encoding(file_path)
            content = Path(file_path).read_text(encoding=encoding)
            lines = content.split("\n")
            numbered_lines = "\n".join(f"{i+1:4d} | {line}" for i, line in enumerate(lines))
            return numbered_lines
        return await asyncio.to_thread(_read)
    except Exception as e:
        return f"读取文件时出错: {str(e)}"


def _auto_update_memory_index(file_path: str) -> None:
    """当写入记忆目录下的 .md 文件时，自动重建 MEMORY.md 索引"""
    try:
        from memory import get_memory_dir
        mem_dir = str(get_memory_dir())
        if file_path.startswith(mem_dir) and file_path.endswith(".md") and not file_path.endswith("MEMORY.md"):
            from memory import _update_memory_index
            _update_memory_index()
    except Exception:
        pass


async def write_file(file_path: str, content: str):
    try:
        def _write():
            path = Path(file_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

            # 写入记忆目录下的 .md 文件时自动重建索引
            _auto_update_memory_index(str(path))

            lines = content.split("\n")
            line_count = len(lines)
            # 返回前30行内容预览
            preview = '\n'.join(f"{i+1:4d} | {l}" for i, l in enumerate(lines[:30]))
            trunc = f"\n  ... ({line_count} lines total)" if line_count > 30 else ""

            return f"已写入 {file_path} ({line_count} 行)\n\n{preview}{trunc}"
        return await asyncio.to_thread(_write)
    except Exception as e:
        return f"写入文件时出错: {e}"

async def edit_file(file_path: str, old_string: str, new_string: str) -> str:
    """修改某个文件的内容，该内容必须是唯一的"""
    try:
        def _edit():
            encoding = detect_file_encoding(file_path)
            with open(file_path, "r", encoding=encoding) as f:
                content = f.read()

            if old_string not in content:
                return f"错误: 在 {file_path} 中未找到 old_string"
                
            count = content.count(old_string)
            if count > 1:
                return f"错误: old_string 在 {file_path} 中出现了 {count} 次，必须唯一。"
            
            updated = content.replace(old_string, new_string)

            with open(file_path, "w", encoding="utf-8") as f:
                f.write(updated)

            old_lines = old_string.split("\n")
            new_lines = new_string.split("\n")
            
            diff_output = [f"已成功编辑 {file_path}"]
            diff_output.append("")
            
            max_old_len = len(str(len(old_lines)))
            max_new_len = len(str(len(new_lines)))
            
            for i, line in enumerate(old_lines):
                diff_output.append(f"{i+1:>{max_old_len}} | -{line}")
                
            for i, line in enumerate(new_lines):
                diff_output.append(f"{'':>{max_old_len}} | +{line}")
            
            total_lines = updated.count("\n") + 1
            diff_output.append(f"\n  ({total_lines} lines total)")
            
            return "\n".join(diff_output)
        return await asyncio.to_thread(_edit)
    except Exception as e:
        return f"编辑文件时出错: {str(e)}"


async def list_files(pattern: str, path: str="./") -> str:
    import glob as globmod

    try:
        def _list():
            base = path or "."
            all_matches = globmod.glob(os.path.join(base, pattern), recursive=True)
            hits: list[str] = []
            for f in all_matches:
                # 过滤掉 node_modules 和 .git 目录下的内容
                if "node_modules" in f or ".git" in f.split(os.sep):
                    continue
                if os.path.isdir(f):
                    # 目录在末尾加上斜杠标识
                    hits.append(f + os.sep)
                else:
                    # 文件保持原样
                    hits.append(f)
            hits = hits[:200]
            return "\n".join(hits) if hits else "没有找到匹配模式的文件。"
        return await asyncio.to_thread(_list)
    except Exception as e:
        return f"列出文件时出错: {str(e)}"


async def grep_search(pattern: str, path: str) -> str:
    # Prefer the system grep; fall back to a tiny Python walker if it isn't there.
    try:
        out = await asyncio.to_thread(
            subprocess.run,
            ["grep", "--line-number", "--color=never", "-r", "--", pattern, path or "."],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 1:
            return "未找到匹配项。"
        if out.returncode != 0:
            return f"错误: {out.stderr}"
        lines = [l for l in out.stdout.split("\n") if l]
        output = "\n".join(lines[:100])
        if len(lines) > 100:
            output += f"\n... 还有 {len(lines) - 100} 个匹配项"
        return output
    except FileNotFoundError:
        return await asyncio.to_thread(_grep_py, pattern, path or ".")
    except Exception as e:
        return f"错误: {e}"


def _grep_py(pattern: str, base: str) -> str:
    """python实现的grep

    Args:
        pattern (str): _description_
        base (str): _description_

    Returns:
        str: _description_
    """
    try:
        rx = re.compile(pattern)
    except re.error as e:
        return f"错误: 无效的正则表达式: {str(e)}"
    matches: list[str] = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
        for name in files:
            full = os.path.join(root, name)
            try:
                for i, line in enumerate(open(full, encoding="utf-8"), 1):
                    if rx.search(line) and len(matches) < 100:
                        matches.append(f"{full}:{i}:{line.rstrip()}")
            except Exception:
                pass
    return "\n".join(matches) if matches else "未找到匹配项。"


async def run_shell(command: str) -> str:
    """运行shell命令，串行执行，shell执行完毕才会返回结果

    Args:
        command (str): _description_

    Returns:
        str: _description_
    """
    try:
        result = await asyncio.to_thread(
            subprocess.run, command, shell=True, capture_output=True, text=True, timeout=30
        )
        if result.returncode != 0:
            stderr = f"\nStderr: {result.stderr}" if result.stderr else ""
            stdout = f"\nStdout: {result.stdout}" if result.stdout else ""
            return f"命令失败 (退出码 {result.returncode}){stdout}{stderr}"
        return result.stdout or "(无输出)"
    except subprocess.TimeoutExpired:
        return "命令 30 秒后超时"
    except Exception as e:
        return f"错误: {str(e)}"


async def web_fetch(url: str, max_length: int = 50000) -> str:
    """获取网页内容，支持HTML清理和内容截断
    
    Args:
        url: 要获取的URL
        max_length: 最大返回长度，默认50000字符
        
    Returns:
        网页文本内容或错误信息
    """
    try:
        def _fetch():
            # 创建请求对象，设置User-Agent和超时
            req = Request(
                url,
                headers={"User-Agent": "mini-claude/1.0"}
            )
            
            # 发送请求，设置30秒超时
            with urlopen(req, timeout=30) as response:
                # 检查HTTP状态码
                if response.status != 200:
                    return f"HTTP 错误: {response.status} {response.reason}"
                
                # 获取Content-Type
                content_type = response.headers.get('Content-Type', '')
                
                # 读取内容
                text = response.read().decode('utf-8', errors='ignore')
                
                # 如果是HTML内容，进行清理
                if 'html' in content_type.lower():
                    text = _clean_html(text)
                
                # 截断过长内容
                if len(text) > max_length:
                    text = text[:max_length] + f"\n\n[... 已在 {max_length} 字符处截断]"
                
                return text or "(空响应)"
        return await asyncio.to_thread(_fetch)
    except socket.timeout:
        return "错误: 请求超时 (30s)"
    except HTTPError as e:
        return f"HTTP 错误: {e.code} {e.reason}"
    except URLError as e:
        return f"获取 {url} 时出错: {e.reason}"
    except Exception as e:
        return f"获取 {url} 时出错: {str(e)}"

def _clean_html(text: str) -> str:
    """清理HTML内容：移除script/style标签，处理HTML实体"""
    # 移除 script 标签及其内容
    text = re.sub(r'<script[\s\S]*?</script>', '', text, flags=re.IGNORECASE)
    
    # 移除 style 标签及其内容
    text = re.sub(r'<style[\s\S]*?</style>', '', text, flags=re.IGNORECASE)
    
    # 将HTML标签替换为空格
    text = re.sub(r'<[^>]+>', ' ', text)
    
    # 处理HTML实体
    text = html.unescape(text)
    
    # 清理多余空白：多个空格变一个，多个换行变两个
    text = re.sub(r'\s{2,}', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    return text.strip()