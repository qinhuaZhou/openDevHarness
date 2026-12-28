# OpenDevHarness 进度与验收

2026-12-28 · Windows 本地工作区 · 按 [开发路线](../../handoff/docs/03-roadmap.md) 逐项对照

**可以在本机复现的主流程**　从内置注册需求生成 5 个文件，审核、门禁、候选预览、临时仓库合并、复检、打包、启动服务，最后验证页面资源与并发注册并清理。[16 步演练](../../runs/b88e7c7a59f347a1b41cf25879c0db39/delivery.json) 的两次并发请求一成一败，账号与事件各写入一次。构建和运行的制品摘要相同。审核使用演练数据，前端使用 Node 模拟 DOM。

| 任务 | 已实现并验证的部分 | 还没有完成或需要外部环境的部分 |
|---|---|---|
| T01 可信验收 | 结构化统计、退出状态、跳过和空套件拒绝、源码字节校验 | 对抗不可信代码仍依赖隔离环境，在进程内取证有局限 |
| T02 模型诊断 | 适配器、CLI 选项、独立环境、脱敏、按阶段预检 | Codex 真实隔离执行，Claude CLI 和凭证 |
| T03 恢复与预算 | SQLite 检查点、租约、费用未知处理、超时、重复失败停止、评估 | 真实模型费用核对和长任务压测 |
| T04 独立验证 | 扫描结果判定、绑定树与策略、全项目扫描命令与异常测试 | Docker、Gitleaks、Trivy、SonarScanner 与 SonarQube 实例联调 |
| T05 仓库授权 | 临时 Git 仓库、签名进程、授权防重放、MR 预览与提交适配、审批审计 | 受保护服务账号、隔离 GitLab 的 SSH 推送、钩子与审批实测 |
| T06 测试交付 | 本地合并复核、启动、健康检查、并发验收、清理失败判定；临时镜像流程用命令替身验证 | 按镜像摘要真实部署及故障清理演练 |
| T07 原型与项目 | 静态 HTML、Markdown、JSON 输入，审核页、OpenAPI、前后端补丁、模型候选导入 | 范围限注册表单，真实 Playwright UI 启动受权限限制，用户草稿仍待确认 |
| T08 双模型盲测 | Claude 适配器与[固定数据集演练](../../runs/70c71975e3554880934106ea66eef1d7/blind.json) | 真实 Codex / Claude 对比，不能以演练成绩判断模型优劣 |
| T09 知识库 | 固定 Git 版本、权限过滤、检索、只读 MCP 进程、显式模型上下文 | 企业权限源和实际客户端联调 |
| T10 可观测性与分发 | [本地控制台](../../runs/console.html)、[离线追踪](../../runs/6df437160ee2/trace.json)、中英文教程、[依赖盘点](dependencies.md)、可重复打包 | Linux CI、独立发布扫描、许可证与发布范围复核，尚未公开发布 |

## 环境与下一步

- 本机默认预检中 offline_project 和 publisher_tools 可用。后者只说明本地工具存在，远端连接和权限未验证。
- [浏览器预检记录](../../runs/packages/OpenDevHarness-25780732ce896a84.browser.json) 来自新版 ZIP 的独立解压目录。默认配置仅执行表单脚本，未找到 Playwright 和浏览器路径。进程级指定 NODE_PATH 和 ODH_BROWSER 后，Edge、Chrome 均通过脚本与真实 HTTP，UI 均因 browser_permission_denied 被拦截。三次检查均按预期返回 1，未降低浏览器沙箱要求。
- 在有浏览器启动权限的环境执行 `python -B -m harness.preflight --stage browser --exercise`。确认 script、http、ui 均为 true，exercise_failures 为空，进程退出码为 0。预检只向探测和演练子进程传递所需环境变量，直接运行 harness.browser 的行为保持原样。
- 先在隔离环境补齐 Docker 及两个镜像、浏览器与扫描工具。按 [README](../../README.zh-CN.md) 做严格门禁，确认失败场景不会发放授权。
- 再到专用 GitLab 项目验证拒绝与重试、审核、合并、按摘要部署和清理。公开发布另行决定。
- 本地复现可运行下列命令。演练使用内置模板和临时仓库，无需模型密钥。控制台是生成时的快照，每次新增任务后重新生成。

```powershell
python -B -m harness.preflight --stage offline_project --exercise
python -B -m harness.rehearsal
python -B -m harness.console
python -B -m unittest -q
```

详细过程见 [交接记录](../HANDOFF.md)。本页引用的本地报告不打入源码包。

## 双语文档版本的源码包回归

[英文进度](../STATUS.md) · [源码 ZIP](../../runs/packages/OpenDevHarness-6491ded41dc98694.zip) · [回归报告](../../runs/packages/OpenDevHarness-6491ded41dc98694.regression.json)

四组独立解压回归 207/207 通过。双语文档相对链接、演示、16 步交付及控制台生成均已验证。

## 浏览器预检版本的源码包回归

[源码 ZIP](../../runs/packages/OpenDevHarness-25780732ce896a84.zip) · [完整回归报告](../../runs/packages/OpenDevHarness-25780732ce896a84.regression.json)

- SHA-256 为 `25780732ce896a84a856bfb4e7c7a708a53fd073b524990bfe9ec1c82a338b27`。
- 27 个模块的 206 项测试全部通过，无跳过。项目门禁和签名 21 项、接收与合并 24 项、交付与流程 36 项、其他模块 125 项。四次重建摘要一致。
- 运行 [分组回归脚本](../../verify_package.py) 的 `python -B verify_package.py --plan` 核对清单，`python -B verify_package.py --jobs 4` 从当前工作区重建并验证。

## 本地源码包核对

在可信工作区运行 `python -B audit_package.py`。脚本按当前源码摘要定位 ZIP 和同名 .regression.json，对照 ZIP 字节、内部清单、报告摘要、四组模块、预期与实际数量、退出码和重建结果。缺少报告、重复分组或结果不一致均返回非零。脚本会导入工作区测试模块进行发现。两个脚本及 [专项测试](../../check_package_audit.py) 均留在工作区，未收入 ZIP。

本次核对通过。Python 静态绝对导入均来自标准库、harness、solution 或 acceptance。CJS 字面量 require 引用三个 Node.js 内置模块和 Playwright。新增未分类依赖会使命令返回非零。检查范围不含动态加载、内嵌脚本、传递依赖和外部程序。报告来自本机，未经独立签名。仍需独立扫描、许可复核及发布批准。

运行 `python -B -m unittest check_package_audit -v` 可复验核对逻辑，本次 5/5 通过。

