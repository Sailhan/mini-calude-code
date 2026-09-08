"""记忆系统 -- 基于文件的 4 类型记忆，带 MEMORY.md 索引。
对标 Claude Code 的记忆架构：通过 sideQuery 实现语义召回。
使用线程池适配同步代码库（非 asyncio）。"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from frontmatter import parse_frontmatter, format_frontmatter

# 可调用对象，发送 prompt 并返回模型文本响应。
# 签名: (system: str, user_message: str) -> str
SideQueryFn = Callable[[str, str], str]

# ─── Types ──────────────────────────────────────────────────

VALID_TYPES = {"user", "feedback", "project", "reference"}
MAX_INDEX_LINES = 200
MAX_INDEX_BYTES = 25000


class MemoryEntry:
    __slots__ = ("name", "description", "type", "filename", "content")

    def __init__(self, name: str, description: str, type: str, filename: str, content: str):
        self.name = name
        self.description = description
        self.type = type
        self.filename = filename
        self.content = content


# ─── Paths ──────────────────────────────────────────────────


def _project_hash() -> str:
    return hashlib.sha256(str(Path.cwd()).encode()).hexdigest()[:16]


def get_memory_dir() -> Path:
    d = Path.home() / ".mini-claude" / "projects" / _project_hash() / "memory"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _get_index_path() -> Path:
    return get_memory_dir() / "MEMORY.md"


# ─── Slugify ────────────────────────────────────────────────


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower())
    s = s.strip("_")
    return s[:40]


# ─── CRUD ───────────────────────────────────────────────────


def list_memories() -> list[MemoryEntry]:
    d = get_memory_dir()
    entries: list[MemoryEntry] = []
    for f in sorted(d.glob("*.md")):
        if f.name == "MEMORY.md":
            continue
        try:
            result = parse_frontmatter(f.read_text(encoding="utf-8"))
            meta = result.meta
            if not meta.get("name") or not meta.get("type"):
                continue
            t = meta["type"] if meta["type"] in VALID_TYPES else "project"
            entries.append(MemoryEntry(
                name=meta["name"],
                description=meta.get("description", ""),
                type=t,
                filename=f.name,
                content=result.body,
            ))
        except Exception:
            pass
    entries.sort(key=lambda e: (d / e.filename).stat().st_mtime, reverse=True)
    return entries


def save_memory(name: str, description: str, type: str, content: str) -> str:
    d = get_memory_dir()
    filename = f"{type}_{_slugify(name)}.md"
    text = format_frontmatter({"name": name, "description": description, "type": type}, content)
    (d / filename).write_text(text, encoding="utf-8")
    _update_memory_index()
    return filename


def delete_memory(filename: str) -> bool:
    filepath = get_memory_dir() / filename
    if not filepath.exists():
        return False
    filepath.unlink()
    _update_memory_index()
    return True


# ─── Index ──────────────────────────────────────────────────


def _update_memory_index() -> None:
    memories = list_memories()
    lines = ["# Memory Index", ""]
    for m in memories:
        lines.append(f"- **[{m.name}]({m.filename})** ({m.type}) -- {m.description}")
    _get_index_path().write_text("\n".join(lines))


def load_memory_index() -> str:
    index_path = _get_index_path()
    if not index_path.exists():  # 路径不存在，就返回
        return ""
    content = index_path.read_text(encoding="utf-8")
    lines = content.split("\n")
    if len(lines) > MAX_INDEX_LINES:
        content = "\n".join(lines[:MAX_INDEX_LINES]) + "\n\n[... 已截断，记忆条目过多 ...]"
    if len(content.encode()) > MAX_INDEX_BYTES:
        content = content.encode()[:MAX_INDEX_BYTES].decode("utf-8", errors="replace") + "\n\n[... 已截断，索引过大 ...]"
    return content


# ─── Memory Header (lightweight scan) ──────────────────────

class MemoryHeader:
    __slots__ = ("filename", "file_path", "mtime_ms", "description", "type")

    def __init__(self, filename: str, file_path: str, mtime_ms: float,
                 description: str | None, type: str | None):
        self.filename = filename
        self.file_path = file_path
        self.mtime_ms = mtime_ms
        self.description = description
        self.type = type


MAX_MEMORY_FILES = 200
MAX_MEMORY_BYTES_PER_FILE = 4096
MAX_SESSION_MEMORY_BYTES = 60 * 1024


def scan_memory_headers() -> list[MemoryHeader]:
    d = get_memory_dir()
    headers: list[MemoryHeader] = []
    for f in d.glob("*.md"):
        if f.name == "MEMORY.md":
            continue
        try:
            stat = f.stat()
            raw = f.read_text(encoding="utf-8")
            first30 = "\n".join(raw.split("\n")[:30])
            result = parse_frontmatter(first30)
            meta = result.meta
            t = meta.get("type")
            headers.append(MemoryHeader(
                filename=f.name,
                file_path=str(f),
                mtime_ms=stat.st_mtime * 1000,
                description=meta.get("description"),
                type=t if t in VALID_TYPES else None,
            ))
        except Exception:
            pass
    headers.sort(key=lambda h: h.mtime_ms, reverse=True)
    return headers[:MAX_MEMORY_FILES]


def format_memory_manifest(headers: list[MemoryHeader]) -> str:
    lines = []
    for h in headers:
        tag = f"[{h.type}] " if h.type else ""
        ts = datetime.fromtimestamp(h.mtime_ms / 1000, tz=timezone.utc).isoformat()
        if h.description:
            lines.append(f"- {tag}{h.filename} ({ts}): {h.description}")
        else:
            lines.append(f"- {tag}{h.filename} ({ts})")
    return "\n".join(lines)


# ─── Memory Age / Freshness ────────────────────────────────

def memory_age(mtime_ms: float) -> str:
    days = max(0, int((time.time() * 1000 - mtime_ms) / 86_400_000))
    if days == 0:
        return "今天"
    if days == 1:
        return "昨天"
    return f"{days} 天前"


def memory_freshness_warning(mtime_ms: float) -> str:
    days = max(0, int((time.time() * 1000 - mtime_ms) / 86_400_000))
    if days <= 1:
        return ""
    return (f"此记忆已有 {days} 天。记忆是时间点上的观察，而非实时状态"
            "——关于代码行为的描述可能已过时。"
            "在断言为事实之前，请根据当前代码进行验证。")


# ─── Semantic Recall (sideQuery) ────────────────────────────

SELECT_MEMORIES_PROMPT = """你正在为 AI 编程助手选择有用的记忆，以帮助它处理用户的查询。你会收到用户的查询和一份可用记忆文件列表（包含文件名和描述）。

返回一个 JSON 对象，包含 "selected_memories" 数组，其中是明确有用的记忆文件名（最多 5 个）。只包含你确信会有所帮助的记忆。
- 如果你不确定某条记忆是否有用，不要包含它。
- 如果没有任何记忆明显有用，返回空数组。"""


class RelevantMemory:
    __slots__ = ("path", "content", "mtime_ms", "header")

    def __init__(self, path: str, content: str, mtime_ms: float, header: str):
        self.path = path
        self.content = content
        self.mtime_ms = mtime_ms
        self.header = header


def select_relevant_memories(
    query: str,
    side_query: SideQueryFn,
    already_surfaced: set[str],
) -> list[RelevantMemory]:
    headers = scan_memory_headers()  # 扫描所有记忆文件，获取文件头信息
    if not headers:
        return []

    candidates = [h for h in headers if h.file_path not in already_surfaced]
    if not candidates:
        return []

    manifest = format_memory_manifest(candidates)  # 格式化记忆文件列表，包含文件名和描述

    try:
        text = side_query(
            SELECT_MEMORIES_PROMPT,
            f"Query: {query}\n\nAvailable memories:\n{manifest}",
        )

        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return []

        parsed = json.loads(match.group(0))
        selected_filenames = set(parsed.get("selected_memories", []))

        selected = [h for h in candidates if h.filename in selected_filenames][:5]

        result: list[RelevantMemory] = []
        for h in selected:
            content = Path(h.file_path).read_text(encoding="utf-8")
            if len(content.encode()) > MAX_MEMORY_BYTES_PER_FILE:
                content = content[:MAX_MEMORY_BYTES_PER_FILE] + "\n\n[... 已截断，记忆文件过大 ...]"
            freshness = memory_freshness_warning(h.mtime_ms)
            header_text = (
                f"{freshness}\n\n记忆: {h.file_path}:" if freshness
                else f"记忆 (保存于 {memory_age(h.mtime_ms)}): {h.file_path}:"
            )
            result.append(RelevantMemory(
                path=h.file_path, content=content,
                mtime_ms=h.mtime_ms, header=header_text,
            ))
        return result
    except Exception as e:
        if "cancel" in str(e).lower():
            return []
        print(f"[memory] 语义召回失败: {e}")
        return []


# ─── Prefetch Handle ────────────────────────────────────────

_memory_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)


class MemoryPrefetch:
    def __init__(self, future: concurrent.futures.Future):
        self._future = future
        self._result: list[RelevantMemory] | None = None
        self.consumed = False

    @property
    def settled(self) -> bool:
        return self._future.done()

    def result(self) -> list[RelevantMemory]:
        if self._result is None:
            try:
                self._result = self._future.result(timeout=0)
            except Exception:
                self._result = []
        return self._result


def start_memory_prefetch(
    query: str,
    side_query: SideQueryFn,
    already_surfaced: set[str],
    session_memory_bytes: int,
) -> MemoryPrefetch | None:
    stripped = query.strip()
    cjk_count = len(re.findall(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", stripped))
    # 如果用户查询中 CJK 字符少于 2 个，且没有空格（即对于英文来说是单个单词），则判定为"太短，不值得触发记忆召回"，直接跳过预取
    if cjk_count < 2 and not re.search(r"\s", stripped):
        return None

    if session_memory_bytes >= MAX_SESSION_MEMORY_BYTES:
        return None

    d = get_memory_dir()
    has_memories = any(f.suffix == ".md" and f.name != "MEMORY.md" for f in d.iterdir())
    if not has_memories:
        return None

    future = _memory_executor.submit(
        select_relevant_memories, query, side_query, already_surfaced
    )
    return MemoryPrefetch(future)


def format_memories_for_injection(memories: list[RelevantMemory]) -> str:
    parts = []
    for m in memories:
        parts.append(f"<system-reminder>\n{m.header}\n\n{m.content}\n</system-reminder>")
    return "\n\n".join(parts)


# ─── System prompt section ──────────────────────────────────


def build_memory_prompt_section() -> str:
    index = load_memory_index()
    memory_dir = str(get_memory_dir())

    return f"""# 记忆系统

你有一个持久化、基于文件的记忆系统，位于 `{memory_dir}`。

## 记忆类型
- **user**: 用户角色、偏好、知识水平
- **feedback**: 用户的纠正和指导（包含 Why + How to apply）
- **project**: 进行中的工作、目标、截止日期、决策
- **reference**: 外部资源的指针（URL、工具、仪表盘）

## 如何保存记忆
使用 write_file 工具创建带 YAML frontmatter 的记忆文件：

```markdown
---
name: 记忆名称
description: 一行描述
type: user|feedback|project|reference
---
记忆内容。
```

保存到: `{memory_dir}/`
文件名格式: `{{type}}_{{slugified_name}}.md`

MEMORY.md 索引在你写入记忆目录时自动更新 -- 不要手动更新它。

## 什么不该保存
- 代码模式或架构（读代码即可）
- Git 历史（使用 git log）
- 已在 CLAUDE.md 中的内容
- 临时任务细节

## 何时召回
当用户要求你记住或回忆，或者之前的上下文似乎相关时。
{chr(10) + "## 当前记忆索引" + chr(10) + index if index else chr(10) + "(尚未保存任何记忆。)"}"""