# 运行配置

[文档首页](../README.md) · [English](../en/configuration.md) · [中文完整指南](../../README.zh-CN.md)

## 浏览器

运行 `python -m harness.preflight --stage browser --exercise`。用 NODE_PATH 指定可信 Node 模块目录，ODH_BROWSER 指定浏览器可执行文件的绝对路径。script 使用模拟 DOM，http 验证接口，ui 启动真实浏览器。若出现 browser_permission_denied，请在允许启动沙箱浏览器的环境复验。

## 模型、预算与恢复

用 `python -m harness doctor` 检查 Codex，追加 `--agent claude` 检查 Claude Code。真实任务需要已配置的执行器、Docker 和预置的 python:3.12-slim。Codex 可通过 --codex-home 设置独立目录。Claude Code 使用 ANTHROPIC_API_KEY。调用前确认需求、代码和日志可以发送给目标服务。

--max-seconds 包含中断等待时间，--max-tokens 在调用返回后检查累计用量，单次请求仍可能超额。恢复时保留原参数，追加 --resume 和原任务目录。用 `python -m harness.benchmark` 可离线演练三个固定任务。

## 知识检索

可信宿主根据身份选择受保护的配置。配置固定项目、角色、Git 提交和文档范围。harness.knowledge 支持本地查询，harness.knowledge_mcp 通过标准输入输出提供只读工具。向模型发送片段需同时配置 model_context 和逐文档的 send_to_model 权限。具体配置示例见中文完整指南 T09。
