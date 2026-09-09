---
name: commit
description: 创建带有描述性消息的 git commit
when_to_use: 当用户要求提交更改或说"commit"时
allowed-tools: run_shell, read_file
user-invocable: true
---
查看当前的 git diff 和暂存区更改。按照 conventional commits 格式编写清晰、简洁的 commit message。

用户请求: $ARGUMENTS

项目技能目录: ${CLAUDE_SKILL_DIR}