# 目标架构与业务契约

以下是设计方案。已实现范围只认 CONTEXT.md、源码和测试。采用两种运行方式。Lite 面向学习者，CLI + 文件报告 + 本地 Git + 模拟 Agent，无需付费。Full 面向团队，增加集中控制、独立验证、GitLab 与测试部署。优先让相同任务、策略和报告结构在两种模式复用。

## 交付流程

```mermaid
flowchart TD
 A["原型与 PRD"] --> B["需求澄清与产品确认"]
 B --> C["锁定验收用例与接口契约"]
 C --> D["任务依赖与影响范围"]
 D --> E["独立工作区生成补丁"]
 E --> F["构建、独立测试与扫描"]
 F --> G{"验证结果"}
 G -->|代码问题| H{"还有预算"}
 H -->|有| I["最小修复"]
 I --> F
 H -->|无| J["交给人工"]
 G -->|环境故障| K["恢复并复验"]
 K --> F
 G -->|通过| L["签名并推送候选提交"]
 L --> M["合并请求与 CI 独立复检"]
 M --> N["审批合并与构建镜像"]
 N --> O["部署测试环境并验收"]
```

## 需求和验证例子

输入支持从文本开始，后续接入截图、Figma、Axure 导出文件和 Issue。原型只能说明可见交互。验证码策略、唯一性范围、失败码、幂等键和数据留存需确认。保存输入版本与确认人，变动时重新基线化。

| 需求编号 | 输入 | 必须验证的结果 |
|---|---|---|
| REG-01 | 号码 60-123 和 60 123，同时发起两个已验证请求 | True 与 False 各一次，accounts 和 events 各一条 60123 |
| REG-02 | verified 为 False 或清洗后为空 | 返回 False，两张表都为空 |
| REG-03 | 不同号码 101 和 102 | 两次成功，每个号码各有一条账户和事件 |
| REG-04 待补 | 写入事件时触发数据库错误 | 事务回滚，无孤立账号，错误可诊断 |
| REG-05 待补 | 注册接口重复请求，页面刷新 | 未重复开户，页面提示符合确认后的契约 |

目前仅用 SQLite 模拟已验证号码与事件。没有真实短信、HTTP、消息总线或 UI。并发屏障验证同时发起，仍需多轮调度测试。后续使用数据库唯一约束保证并发一致性、同事务 outbox 保存事件、消费者按事件 ID 去重。页面由 Playwright 检查 DOM、网络和异常态，截图比较仅作辅助。

## 控制层与执行层边界

- 控制层接收任务、解析依赖、分配预算、检查权限并存储检查点。先用 Python 显式状态机；需要人工审批、扇出与恢复时再评估 LangGraph。服务化可用 FastAPI 与 PostgreSQL，Redis 仅用于缓存或限流。
- 逻辑角色为需求、架构、计划、前端、后端、测试、评审、修复。一个执行器可串行承担多个角色。验证、签名与发布由程序执行，模型不能自批。
- 统一执行接口 generate(task, snapshot, feedback, limits) 返回补丁或单文件、usage、执行状态和诊断。编码执行器为 Codex CLI，后续接 Claude Code。模型、供应商、认证目录和 CLI 版本独立记录。当前版仅收单文件文本。
- 每任务独立 Git worktree 和容器。测试用例从控制方持有的基线加载。将实际候选与验证器分进程或分容器，避免共享测试内存。验证器只读候选，通过受控接口验证行为。签名者和发布者分权。
- 企业知识库按项目和权限检索 ADR、规范与历史缺陷。当前提交的接口定义、AST、LSP 符号优先，再用 BM25 和向量召回、RRF 融合及重排补充。保留来源、版本和 token 预算。MCP 仅开放角色所需的工具。
- 后续控制台 Vue3 + TypeScript 展示任务时间线、diff、门禁与成本，观测用 OpenTelemetry 等。测试环境先从 Docker Compose 起步，团队版可按 MR 使用 Kubernetes 命名空间与 Helm，关闭 MR 清理资源。

## 建议存储与 API

tasks(id, project, requirement_hash, base_sha, suite_hash, policy_hash, status, version)
attempts(task_id, attempt, engine, model, candidate_sha, status, usage, elapsed_ms, log_ref)
checks(attempt_id, rule_id, result, evidence_hash, reason)
deliveries(task_id, target, commit_sha, image_digest, receipt, state)
events(task_id, sequence, time, actor, action, evidence_ref)

任务与轮次联合唯一，投递按目标和提交去重。工件保存到有访问控制的对象存储，表中只存引用、摘要与保留到期时间。API 草案为 POST /tasks、GET /tasks/{id}、GET /tasks/{id}/events、POST /tasks/{id}/approve、POST /tasks/{id}/cancel。写操作校验权限、版本与幂等键。
