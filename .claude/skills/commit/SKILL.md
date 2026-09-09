---
name: commit
description: 创建带有描述性消息的 git commit 并推送到远程仓库
when_to_use: 当用户要求提交更改、推送代码或说"commit"/"push"时
allowed-tools: run_shell, read_file
user-invocable: true
---
查看当前的 git diff 和暂存区更改。如果有更改未提交，先提交更改。按照 conventional commits 格式编写清晰、简洁的 commit message。
提交后执行 git push 将所有内容更改推送到远程仓库。

用户请求: $ARGUMENTS

项目技能目录: ${CLAUDE_SKILL_DIR}