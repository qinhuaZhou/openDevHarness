# 运行环境与依赖清单

[English](../en/dependencies.md) · [中文指南](../../README.zh-CN.md)

仓库根目录的 [LICENSE](../../LICENSE) 包含 Apache License 2.0 文本。以下为源码和调用入口盘点，未对第三方软件的再分发许可作法律结论。

| 用途 | 工具与运行条件 | 可离线验证的范围 |
|---|---|---|
| 基础 CLI、报告与控制台 | Python 3.11+ 标准库、SQLite | 内置样例、HTML 快照、追踪文件 |
| 仓库、签名与交付演练 | Git、OpenSSL | 临时仓库、接收钩子、签名验签、回环 HTTP |
| 前端 | Node.js，完整 UI 另需 Playwright 和 Chromium 或 Edge | 模拟 DOM 不需要 Playwright |
| 模型 | Codex CLI 或 Claude Code CLI，独立凭证与获准的模型端点 | MockAdapter 与 CLI 替身 |
| 隔离执行 | Docker、预置 python:3.12-slim 镜像，模型项目另需 ODH_UI_IMAGE | 可测试命令构造，实际运行需要服务 |
| 扫描 | Gitleaks、Trivy、SonarScanner、支持分支分析的 SonarQube | 可验证结果解析和拒绝路径 |
| 外部提交 | GitLab API、SSH、受保护签名目录、pre-receive | 本地裸仓库与 API 替身 |

本次 Windows 工作区使用 Python 3.14.4、Git 2.52.0.windows.1 和 Node.js 24.15.0。运行时 Python 导入只涉及标准库、本项目模块和当次任务的 solution、acceptance。未在源码中打包第三方程序、浏览器二进制或容器镜像。版本清单仅记录实测环境。

## 发布前仍需核对

- 冻结发布内容，检查来源、许可、第三方声明及适用的 NOTICE。
- 对预发布目录运行独立凭证和依赖扫描，检查报告再决定是否发布。
- 排除本地账号配置、授权目录、临时密钥、企业代码、运行报告与个人路径。
- 复验 Linux CI、Windows、本地 ZIP、真实浏览器、隔离扫描环境及 GitLab 接收策略。
- 明确公开仓库、名称、版本和发布授权。本地生成的交付演练报告不构成公开发布批准。
