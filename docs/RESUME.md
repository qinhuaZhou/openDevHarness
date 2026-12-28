# OpenDevHarness 接续记录 · 2026-12-18

工作目录 F:\openDevHarness 无 .git。详见 docs/HANDOFF.md 和 README 的 T07 章节。

## T07 第二阶段

已支持从可信已有仓库的本地分支生成注册模块的新增和替换预览。python -m harness.project <仓库路径> 默认为 main 和 apps/registration。确认绑定提交、路径、内容和补丁。浏览器验收支持已确认目录配合 --repo。当前仍限五文件注册模板，正式发布门禁只接受单文件。

## 验证与下一步

- 新增专项 5/5，全量 81/82，已有 Git signal pipe 测试仍受限。demo、预期拦截和 delivery 都符合预期。
- python -m harness.browser --script-only 通过（模拟 DOM，真实接口）。--api-only 通过，需 Node 能加载 playwright。完整浏览器启动在本机报 spawn EPERM，需在具备浏览器进程通信权限的环境复验 UI。
- 保留原始注册原型草稿 runs/ff28f047a72d4ddcb38777b52364eefd，不代用户确认。下一阶段可扩展项目级验收和多文件发布策略。Docker、真实 GitLab 及扫描服务联调继续暂缓。

## T07 第三阶段 · 2026-12-18

新增 python -m harness.project_gate <已有仓库> <已确认的项目导出目录>。执行项目语法、可信模块验收和 Node 模拟 DOM 测试。LOCAL_PASS 不授权发布。受保护的 --authorize 模式要求 Docker 项目验收、扫描、真实浏览器和独立批准配置，签发 v3 多文件授权。命令本身不推送。用法见 README 末尾。
新增专项 7/7，全量 88/89，唯一错误仍是 Windows Git signal pipe。真实 Git 裸仓库接收和签名已测试，外部服务为替身。下一步是隔离环境实测和 v3 授权到 GitLab MR 的衔接。不要自动确认用户草稿或跳过正式门禁。

## 2026-12-28 T07 第四阶段 多文件 MR

新增 harness.project_mr，默认预览。显式提交时从受保护目录读取目标、审批、公钥、签名并校验 v3。复用 GitLab 分支核对和 MR 去重，推送采用仅创建新分支的租约。见 README。python -B -m unittest tests.test_project_gate tests.test_mr tests.test_receive -q 退出 0，21/21。真实 OpenSSL、本地 Git 对象、裸仓库钩子和重放检查，GitLab API、SSH 传输和外部扫描使用替身。未代确认、未外推。project_gate.py 变化后旧审批策略需重审。python -B -m harness.live 返回 BLOCKED，本地 Git 样例通过，缺 Docker、三项扫描工具和 Sonar 配置。

## 2026-12-28 T07 第五阶段 本地合并复验

新增 harness.project_delivery。检查双亲、分支和完整树后，只对匹配内置模板的注册模块进行打包、健康检查、页面和契约字节核对、并发 HTTP 验收及清理。python -B -m unittest tests.test_project tests.test_delivery tests.test_prototype -q 退出 0，22/22。合并为临时 Git 样例。服务模板改动后需重新生成并审核旧导出。进程级配置本机 Playwright 和 Edge，python -B -m harness.browser 的 HTTP 通过，UI 仍报 spawn EPERM。未验证实际 GitLab 审批和部署。

## 2026-12-28 T07 第六阶段 Markdown 需求

新增 harness/prd.py 和 example/registration.md。两个原型入口均可读取结构化 Markdown，验收映射、原文和摘要进入审核。python -B -m unittest tests.test_prd tests.test_prototype -q 退出 0，11/11。python -B -m harness.prototype example/registration.md 生成未确认草稿 runs/c86166a8f7d64b6497016d96b5108725。仍限注册流程。

## 2026-12-28 T07 第七阶段 模型后端接入

harness.project --candidate 接受匹配内置需求和套件的成功 Codex 任务。项目确认封存源码。主机演示拒绝模型实现，项目验收使用 Docker，UI 镜像 ID 纳入策略。首次专项 15/16，修正 tmpfs 参数构造后 python -B -m unittest tests.test_generated tests.test_project_gate -q 退出 0，16/16。CLI 产物为合成样例，容器命令和外部服务用替身，未实测真实模型或 Docker。

## 2026-12-28 Windows 本地接收修复

Windows 可信 local_demo 使用 Git receive-pack 直接接收对象包。python -B -m unittest tests.test_flow -q 退出 0，8/8，原 test_repair_and_git 和新增拒绝钩子、冲突、非裸仓库均通过。外部 git push 未更改，原系统 sh.exe 权限问题仍存在。

## 2026-12-28 T08 第一阶段 Claude Code

Windows 修复后全量 python -B -m unittest -q 退出 0，109/109。新增 Claude Code 入口、doctor --agent claude、隔离环境和失败处理，接入断点恢复、预算、eval 与项目导入。python -B -m unittest tests.test_claude tests.test_state tests.test_adapters -q 退出 0，28/28。CLI、Docker 使用替身。doctor 实测未找到 Claude Code、API 密钥和 Docker，未调用真实模型。

## 2026-12-28 T08 第二阶段 固定数据集

新增 harness.benchmark 与区间合并样例。python -B -m harness.benchmark 退出 0，runs/9a329979fee94a8cbee5d25df9fe0654/blind.json 离线两例均先失败后修复。python -B -m unittest tests.test_benchmark -v 退出 0，5/5，含模拟双执行器、预算和匿名分数。未运行付费盲测。

## 2026-12-28 T08 补充与 T09 第一阶段

按交接文档补足三个离线案例，增加事件去重。新版 runs/70c71975e3554880934106ea66eef1d7/blind.json 离线 3/3，盲测专项 5/5。新增 harness.knowledge，按只读配置的项目、角色在读取 Git 内容前过滤，固定提交、BM25、中英文检索、Python 符号加权及字节预算。python -B -m unittest tests.test_knowledge -v 退出 0，5/5。只用临时仓库。

## 2026-12-28 T09 第二阶段 MCP

新增 harness.knowledge_mcp，stdio 只读 search_knowledge，配置变化时停止提供工具。python -B -m unittest tests.test_knowledge -q 退出 0，8/8。含真实 Python stdio 子进程、Git 读取、授权变更、参数注入和超长消息。未接入企业身份服务、向量库或外部模型。

## 2026-12-28 T10 第一阶段 本地只读控制台

python -B -m harness.console 已生成 runs/console.html。python -B -m unittest tests.test_console -v 退出 0，4/4。含脱敏字段、嵌套目录排除、异常报告、盲测与交付展示，以及 Node 模拟 DOM 的筛选和详情交互。未实测真实浏览器画面。

## 2026-12-28 T10 第二阶段 追踪与教程

新增 harness.trace 本地 OTLP JSON 导出和中英文上手文档、依赖清单，CI 增加离线盲测和控制台。python -B -m unittest tests.test_trace -q 退出 0，2/2。demo ffa9d4512bb7 首轮拦截后通过，已导出 trace.json。交付 2bb28c8bccb54fd6b62f12f75a0e832a 通过并清理。静态检查发现 Linux 下模拟 tempfile.TemporaryDirectory 可能递归，scratch.py 改用提前绑定的标准库类。未进行许可证法律审查、真实采集器或 Linux 实测。

## 2026-12-28 多文件全流程演练

python -B -m harness.rehearsal 退出 0，runs/49ef0cf6185f4387afe392afa8fd0ffc/delivery.json 的 16 步通过，三条验收标准、五个模块文件，运行包摘要相符，两个并发请求一成一败、账号和事件各一条，清理完成。只在临时仓库模拟样例确认，未触动已有草稿。python -B -m unittest tests.test_rehearsal tests.test_console -q 退出 0，7/7。已刷新控制台。

## 2026-12-28 分阶段预检

T10 后全量 python -B -m unittest -q 退出 0，134/134。新增 harness.preflight，专项 4/4。本机 --stage offline_project 返回 0，进程级配置 Playwright、Edge 后 --exercise 返回 1。脚本和 HTTP 通过，UI 失败。Docker、镜像、扫描器、Sonar 配置、Claude CLI 和凭证缺失。发布工具存在，外部服务未验证。

## 2026-12-28 模型项目合并后隔离复验

新增 project_delivery --isolated，默认主机路径仍拒绝模型源码。python -B -m unittest tests.test_delivery.Delivery.test_real_node_archive tests.test_generated -v 退出 0，8/8。真实可信 zipapp、Node 模拟 DOM、HTTP 并发及错误页面摘要拦截已测。Docker 交付与 Playwright 完整 UI 使用替身。registration.cjs 和项目门禁策略变化，旧审批需要重新核对。

## 2026-12-28 T06 GitLab 只读审计

新增 harness.project_audit。python -B -m unittest tests.test_audit tests.test_project_gate.ProjectGate.test_audit_consumed_grant_and_merge -v 退出 0，3/3。实际 Git 合并对象、签名、公钥和 SQLite 消费记录，GitLab GET 响应用替身。核对独立审批与候选流水线，拒绝覆盖规则、错误项目和分支等。历史审计不授权推送或部署。

## 2026-12-28 T10 源码包和 T06 临时镜像

首个源码包 runs/packages/OpenDevHarness-2e1376d2e7dda0e8.zip，84 个条目，解压后全量 151/151，重建摘要完全一致。此版本先于临时镜像入口。新增 harness.test_environment，限定受保护部署审批与本机 Docker，审计通过后组装本机临时镜像，按摘要验证并清理。python -B -m unittest tests.test_environment tests.test_bundle -q 退出 0，11/11。Docker、GitLab 与扫描服务仍未真实联调。

## 2026-12-28 T07 前后端联合生成

新增 codex/claude --brief 已确认原型，绑定输入、镜像和执行策略。每轮仅允许 solution.py 及 index.html，独立套件和契约不可替换。自动修复、检查点、预算和项目导入均支持 pair.json。主机路径拒绝生成内容。python -B -m unittest tests.test_pair tests.test_state tests.test_generated -q 退出 0，28/28。模型、Docker 和浏览器用替身。未确认用户需求、未发送数据。

## 2026-12-28 T09 第三阶段 模型上下文授权

新增 codex/claude --knowledge 和 --query。项目与角色过滤后只使用显式 send_to_model 文档，执行器、模型名、字节预算和上下文摘要绑定。每轮重新校验。python -B -m unittest tests.test_knowledge tests.test_state tests.test_pair -q 退出 0，32/32。覆盖修复前撤权、恢复时移除上下文及报告不记录原文。使用临时 Git 与模型替身，无真实资料传输。

## 2026-12-28 T07 发布重试与历史授权

修复重签同一提交覆盖旧签名后无法审计。v3 接收端在 used.sqlite 同一事务存签名、原文和时间，审计重新验签并核对接收时间。配置或公钥在接收中变化则回滚。新增 project_mr --check-grant，无网络检查本地目标与签名。收紧异常地址和 API 响应检查，创建或复用 MR 后复核授权。python -B -m unittest tests.test_mr tests.test_project_gate tests.test_receive tests.test_audit -q 退出 0，27/27。旧版无 receipts 表的数据库不能用作历史审计。

## 2026-12-28 T07 到 T06 贯通验证

扩展 tests.test_project_gate.ProjectGate.test_audit_consumed_grant_and_merge，在同一候选上完整验证项目签名、本地真实增量对象包与 pre-receive、MR 创建、重新签发、双亲合并、GitLab 规则审计、应用打包与 HTTP 并发验收。与 test_signed_and_received 一同执行 2/2。分支传输使用本地 Git 协议，GitLab HTTPS、Docker、扫描服务与浏览器为替身。

## 2026-12-28 T07 本地审核页面

上一版源码包 OpenDevHarness-1f86cc0adea48145.zip 解压全量 170/170，通过后重建 SHA-256 相同。新增 harness.review_page，独立原型或项目草稿均可生成不执行候选脚本的审核页。python -B -m unittest tests.test_review_page -q 退出 0，4/4。包含变更文件名、原文、验收、契约、行级差异和隐藏控制字符标记。已生成 runs/c86166a8f7d64b6497016d96b5108725/review.html，仍为 REVIEW。

## 2026-12-28 T03 与 T07 恢复一致性

增加检查点阶段、轮次与预算重算，拦截不一致检查点。修复前持久化 READY，避免重复运行上一轮验收。原子写入改用独占随机临时文件，写入失败后保留旧版本。python -B -m unittest tests.test_pair tests.test_state tests.test_claude -q 退出 0，32/32。覆盖双文件 UI 验收中断不重复生成、生成结果未知停止、重复恢复、预算与阶段篡改。

## 2026-12-28 T07 表单与浏览器诊断

本机 Node 子进程 stdio=pipe 复现 EPERM，单独用临时空配置启动无头 Edge 在 Mojo 通道创建时报 Windows 拒绝访问。未禁用沙箱，未使用个人浏览器配置。新增 form_contract.py，以受审 OpenAPI 检查标题、按钮、输入类型、字段关联、必填及状态输出。模型前端错误在运行前返回具体反馈。python -B -m unittest tests.test_pair tests.test_prototype tests.test_prd -q 退出 0，21/21。--script-only 和 Playwright --api-only 均通过，真实 UI 未通过。

## 2026-12-28 T04 完整项目的密钥检查与独立扫描配置

Gitleaks 在受保护模式覆盖完整 Git 树，使用独立目录中的默认规则与空忽略文件。Trivy 文件系统和镜像扫描隔离工作目录、忽略文件及可能改变结果的进程配置。Sonar 仍限注册模块。python -B -m unittest tests.test_project_gate tests.test_quality tests.test_live tests.test_environment -q 退出 0，44/44。扫描器用替身，已测旧文件发现问题拒签。策略摘要已变化。

## 2026-12-28 T03 时间预算、重复失败和诊断清理

支持 --max-seconds、--stop-repeated。覆盖生成和验收超时、恢复期间耗时、连续相同代码与错误、反馈中的常见凭证过滤。python -B -m unittest tests.test_state tests.test_pair tests.test_gate tests.test_adapters -q 退出 0，45/45。python -B -m harness demo --max-seconds 15 --stop-repeated 任务 6df437160ee2 先拦截后通过。限时不包括全部准备与资源清理操作，日志清理不能替代凭证扫描。

## 2026-12-28 T07 HTML 原型输入

支持静态注册表单原型，原始 HTML 进入审核摘要，生成模型只收到提取后的表单、业务要求和 OpenAPI。python -B -m unittest tests.test_prd tests.test_pair tests.test_review_page tests.test_bundle -q 退出 0，25/25。已生成 runs/091a989063294f209f6e83b2f997d2f4/review.html，未确认。

## 2026-12-28 T05 独立签名进程

HTML 输入版 e61365a48853dd3e 解压回归 191/191，重建摘要一致。随后新增 harness.signer，操作方固定参数，stdin 仅接受审核摘要，支持防重签、过期重验、签名暂存与回读验证。python -B -m unittest tests.test_signer tests.test_bundle -q 通过 11/11。使用临时 OpenSSL 密钥，扫描服务、浏览器和 Docker 由测试替身提供，未部署。

## 2026-12-28 T10 控制台与追踪

python -B -m unittest tests.test_console tests.test_delivery tests.test_environment tests.test_trace -q 通过 24/24。处理重复步骤、轮次矛盾、清理失败和超出任务范围的时间线。已刷新 runs/console.html 并从 6df437160ee2 生成 trace.json。

## 2026-12-28 T02 按阶段预检

python -B -m unittest tests.test_preflight tests.test_claude tests.test_adapters -q 通过 19/19。实跑 --stage offline_project --exercise 仅执行 script，返回 AVAILABLE。

## 2026-12-28 全量回归与状态表

见 docs/STATUS.md。离线演练 b88e7c7a59f347a1b41cf25879c0db39 全部 16 步通过，已清理。源码包 b6380588e0921a3a 串行总时限 650 秒到期后，独立解压分组运行 203/203 通过，0 跳过，四次重建摘要一致。分组明细见 runs/packages/OpenDevHarness-b6380588e0921a3a.tests.json。verify_package.py 位于工作区，--plan 与自动发现一致，另测实际 3 项计数正反例。外部环境、公开发布及用户审核未执行。

## 2026-12-28 T10 源码包复验

python -B verify_package.py --jobs 4 完整复跑 b6380588e0921a3a，203/203 通过。新增工作区 audit_package.py，核对源码、ZIP、回归报告及静态导入，专项 5/5 通过。报告位置与局限见 docs/STATUS.md。本机预检仍缺 Docker、浏览器配置和扫描工具，未进行外部服务联调或发布。

## 2026-12-28 浏览器预检诊断

harness.preflight 新增 exercise_failures 和浏览器预检子进程环境白名单。专项 9/9，新包 25780732ce896a84 解压回归 206/206，audit_package.py 通过。解压实测默认配置缺 Playwright 和浏览器路径，指定本机模块与 Edge 或 Chrome 后脚本、HTTP 通过，UI 均报 browser_permission_denied。保留 BLOCKED，待允许启动浏览器的环境复验。详见 docs/STATUS.md。
