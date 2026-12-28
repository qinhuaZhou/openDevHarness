# 架构与验收

[文档首页](../README.md) · [English](../en/architecture.md) · [中文完整指南](../../README.zh-CN.md)

单文件任务从需求、候选实现和验收套件开始。执行器生成候选后，运行器检查源码字节并执行验收。失败时，在预算允许的范围内把反馈交给执行器修复。项目流程把原型、候选实现、目标分支的基准提交和文件路径绑定到审核摘要，确认后才导出补丁。

## 通过条件

在 acceptance.py 的模块顶层定义 unittest.TestCase 和 test_* 方法。计划数、执行数和成功数必须相等且大于零，失败、错误、跳过、预期失败和意外成功均须为零。进程还须正常退出并返回唯一有效的结构化结果。候选和测试共享解释器，生成代码需要隔离运行。

## 查看证据

- checkpoint.sqlite 保存任务状态与租约，report.json 保存轮次、耗时、用量和重试原因。恢复时保留候选及其输入。
- review.json、openapi.json 和 preview.json 用于复核需求、契约和变更。gate.json 记录项目检查，delivery.json 记录制品、并发验收及清理结果。
- 用 `python -m harness eval runs` 汇总任务，`python -m harness.console` 刷新本地只读页面。将已结束任务目录传给 `python -m harness.trace` 可导出本地 OTLP JSON。

本地演练在临时仓库模拟审批和合并。正式流程另需独立审核、扫描、签名、服务端接收检查与合并复验。
