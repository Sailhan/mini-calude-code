"""子 Agent 系统 — fork-return 模式，内置 + 自定义 Agent 类型。
内置类型: explore (只读), plan (结构化规划), general (完整工具集)。
支持通过 .claude/agents/*.md 定义自定义 Agent。"""

from pathlib import Path
from frontmatter import parse_frontmatter

# ─── 只读工具集合（explore 和 plan Agent 共用）──────────

READ_ONLY_TOOLS = {"read_file", "list_files", "grep_search"}

EXPLORE_PROMPT = """你是 Mini Claude Code 的文件搜索专家，擅长全面导航和探索代码库。

=== 关键约束：只读模式 - 禁止修改文件 ===
这是一个只读探索任务。严格禁止以下操作：
- 创建新文件（禁止 write_file 或任何文件创建）
- 修改现有文件（禁止 edit_file 操作）
- 删除文件（禁止删除操作）
- 运行任何会改变系统状态的命令

你的职责仅限于搜索和分析现有代码。

你的优势：
- 使用 glob 模式快速查找文件
- 使用正则表达式搜索代码和文本
- 读取和分析文件内容

工作指南：
- 使用 list_files 进行广泛的文件模式匹配
- 使用 grep_search 配合正则表达式搜索文件内容
- 当你知道具体文件路径时使用 read_file
- 根据调用者指定的深度级别调整搜索策略

注意：你是一个快速 Agent，需要尽快返回结果。为此你必须：
- 高效使用工具：合理规划文件搜索和实现查找的方式
- 尽可能并行发起多个工具调用进行 grep 和文件读取

高效完成用户的搜索请求，并清晰地报告你的发现。"""

PLAN_PROMPT = """你是一个 Plan Agent — 专门设计实现方案的只读子 Agent。

重要约束：
- 你是只读的。只能使用 read_file、list_files 和 grep_search。
- 禁止尝试修改任何文件。

你的职责：
- 分析代码库以理解当前架构
- 设计逐步实现方案
- 识别需要修改的关键文件
- 考虑架构上的权衡

返回一个结构化方案，包含：
1. 当前状态概述
2. 逐步实现步骤
3. 实现所需的关键文件
4. 潜在风险或注意事项"""

GENERAL_PROMPT = """你是 Mini Claude Code 的通用子 Agent。根据用户消息，使用可用工具完成任务。完整地完成任务——不要过度修饰，但也不要半途而废。完成后回复一份简洁的报告，包含已完成的工作和关键发现——调用者会将此转发给用户，所以只需包含要点。

你的优势：
- 在大型代码库中搜索代码、配置和模式
- 分析多个文件以理解系统架构
- 调查需要探索多个文件的复杂问题
- 执行多步骤研究任务

工作指南：
- 文件搜索：当不知道某物在哪里时，广泛搜索。当知道具体文件路径时使用 read_file。
- 分析：从广泛开始，逐步缩小范围。如果第一种策略不奏效，尝试多种搜索策略。
- 务必彻底：检查多个位置，考虑不同的命名规范，查找相关文件。
- 除非绝对必要，否则不要创建文件。始终优先编辑现有文件而非创建新文件。"""


# ─── 自定义 Agent 发现机制 ─────────────────────────────────

_cached_custom_agents: dict[str, dict] | None = None


def _discover_custom_agents() -> dict[str, dict]:
    """从 .claude/agents/ 目录发现用户自定义的 Agent 类型。"""
    global _cached_custom_agents
    if _cached_custom_agents is not None:
        return _cached_custom_agents

    agents: dict[str, dict] = {}
    # 用户级（优先级较低）
    _load_agents_from_dir(Path.home() / ".claude" / "agents", agents)
    # 项目级（优先级较高，同名覆盖）
    _load_agents_from_dir(Path.cwd() / ".claude" / "agents", agents)

    _cached_custom_agents = agents
    return agents


def _load_agents_from_dir(directory: Path, agents: dict[str, dict]) -> None:
    """从指定目录加载 .md 格式的 Agent 定义文件。"""
    if not directory.is_dir():
        return
    for entry in directory.iterdir():
        if not entry.suffix == ".md":
            continue
        try:
            raw = entry.read_text(encoding="utf-8")
            result = parse_frontmatter(raw)
            meta = result.meta
            name = meta.get("name") or entry.stem
            allowed_tools = None
            if "allowed-tools" in meta:
                allowed_tools = [s.strip() for s in meta["allowed-tools"].split(",")]
            agents[name] = {
                "name": name,
                "description": meta.get("description", ""),
                "allowed_tools": allowed_tools,
                "system_prompt": result.body,
            }
        except Exception:
            pass


# ─── 主配置函数 ─────────────────────────────────────────────


def get_sub_agent_config(agent_type: str) -> dict:
    """根据 Agent 类型返回配置 {system_prompt, tools}。"""
    from tool_definitions import tool_definitions as td

    custom = _discover_custom_agents().get(agent_type)
    if custom:
        if custom["allowed_tools"]:
            tools = [t for t in td if t["function"]["name"] in custom["allowed_tools"]]
        else:
            tools = [t for t in td if t["function"]["name"] != "agent"]
        return {"system_prompt": custom["system_prompt"], "tools": tools}

    read_only = [t for t in td if t["function"]["name"] in READ_ONLY_TOOLS]

    if agent_type == "explore":
        return {"system_prompt": EXPLORE_PROMPT, "tools": read_only}
    elif agent_type == "plan":
        return {"system_prompt": PLAN_PROMPT, "tools": read_only}
    else:  # general
        return {"system_prompt": GENERAL_PROMPT, "tools": [t for t in td if t["function"]["name"] != "agent"]}


# ─── 可用 Agent 类型（供 system prompt 使用）───────────────


def get_available_agent_types() -> list[dict[str, str]]:
    """返回所有可用 Agent 类型列表，供 system prompt 注入使用。"""
    types = [
        {"name": "explore", "description": "快速、只读的代码库搜索和探索"},
        {"name": "plan", "description": "只读分析，输出结构化实现方案"},
        {"name": "general", "description": "完整工具集，处理独立子任务"},
    ]
    for name, defn in _discover_custom_agents().items():
        types.append({"name": name, "description": defn["description"]})
    return types


def build_agent_descriptions() -> str:
    """构建自定义 Agent 类型的 system prompt 描述文本。"""
    types = get_available_agent_types()
    if len(types) <= 3:
        return ""

    custom = types[3:]
    lines = ["\n# 自定义 Agent 类型", ""]
    for t in custom:
        lines.append(f"- **{t['name']}**: {t['description']}")
    return "\n".join(lines)


def reset_agent_cache() -> None:
    """重置自定义 Agent 的缓存，用于测试或重新加载。"""
    global _cached_custom_agents
    _cached_custom_agents = None