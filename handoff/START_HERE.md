# OpenDevHarness 本地接手包 · 2026-12-17

目标是独立、可开源、可教学的研发工具。此包仅含文档与提示词。直接使用本地已有的 v0.1.1。已有仓库优先，避免用旧快照覆盖本地工作。

## Windows 最短路径

把外层 ZIP 解压到项目根目录，使本文件位于 F:\openDevHarness\handoff\START_HERE.md。先确认该目录包含 harness 和 tests。已存在同名交接目录时请另选位置，并在提示词中写实际路径。

在 PowerShell 切换到项目目录，用已配置的 codex-gpt 或 codex 开启会话。粘贴下方一段即可。也可复制 prompts/00-接手.txt 的全文。桌面端同样可直接打开项目文件夹，再输入这段话。

> 请先阅读 handoff/CONTEXT.md 和 handoff/prompts/00-接手.txt，按后者执行。以本地代码为准，完成第一项尚未实现的任务、测试并更新交接记录。使用中文。

## 阅读顺序

1. CONTEXT.md 为会话压缩版。下次换模型时也从这里开始。
2. docs/01-design.md 给出目标架构、业务案例与状态转换。docs/02-gates.md 定义门禁、隔离、恢复和评测。
3. docs/03-roadmap.md 按可验证任务推进。docs/04-windows.md 记录 Windows 与 GPT、DeepSeek 的注意事项。
4. prompts/ 分为给开发者的指令、当前程序真实模板、下一阶段可选角色模板。无需一次粘贴全部。
5. docs/05-verification.txt 是交接时对 v0.1.1 的实测输出。SHA256SUMS.txt 用于校验原始交接文件。
6. PROGRESS.md 是本地进度模板。首次使用时复制到实际仓库的 docs/HANDOFF.md，后续更新副本。

无需 GitLab、模型账户或 Docker 即可验证可信的内置案例。在项目根目录执行：

    python -m harness demo

预期 Round 0: BLOCKED，Round 1: PASS。演示只切换预置文件。本地运行结果以实际代码版本为准。
