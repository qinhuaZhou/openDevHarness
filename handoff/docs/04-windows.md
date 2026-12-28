# Windows 与模型配置上下文

在 PowerShell 使用 Set-Location F:\openDevHarness。检查 Get-Location、Test-Path .\harness\__main__.py、python --version、git --version、Get-Command codex、codex --version、codex exec --help。若找不到 harness，先查是否额外嵌套一层，勿从 PyPI 安装同名包。可用 python -I "F:\openDevHarness" demo 验证根入口。用户本机 Python 3.14 需实际验证。

目标是桌面端保留现有配置，CLI 可用 GPT。先前建议在独立 PowerShell 窗口使用下列命令，仅在确实需要初始化 GPT 时执行。已配置 codex-gpt 的用户直接启动即可，无需重新登录。

    New-Item -ItemType Directory -Force "$HOME\.codex-gpt" | Out-Null
    $env:CODEX_HOME = "$HOME\.codex-gpt"
    Remove-Item Env:OPENAI_BASE_URL,Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
    codex login
    codex login status
    codex

用 /model 和 /status 查看当前模型。不要使用 setx 或编辑桌面端配置。独立目录未必覆盖系统级管理策略、代理或外部凭据存储，需核对实际供应商。不要把登录文件放进项目。

两条链路需要分别确认。用于开发项目的交互式 Codex 接收 prompts/00-接手.txt。项目主动调用模型时，Python 子进程寻找 codex 可执行文件，不识别 codex-gpt 函数。v0.1.1 命令带 --ignore-user-config，不能假定会读取自定义 provider。T02 应检查本机 CLI 帮助后设计隔离配置，明确指定使用 GPT 还是自定义提供方，禁止认证失败时自动切换到另一家。不要为开发本项目而递归启动真实模型测试。
