# OpenDevHarness 本地工作记录
每次会话追加一节。没有运行的测试不要标记成功。

## 日期 / 任务编号
- 本地版本与工作目录
- 变更前症状、复现命令
- 已改模块和原因
- 测试命令、退出码、关键断言
- 外部服务实测或替身范围
- 遗留风险、下一项验收条件

## 2026-12-17 / T01 验收结果与跨平台一致性

- F:\openDevHarness 无 .git，README 为 0.1.0，只有 6 项原测试。交接包仅含文档，无法确认 0.1.1 基线。保留现有源码，补齐交接所述目录和 ZIP 入口，未改版本号。
- Windows Python 3.14.4 基线 unittest 全部在临时目录访问时报 WinError 5，demo 首轮 ERROR。旧门禁在模拟进程仅输出 Ran 1 test 和 OK 时误判 PASS。
- harness/worker.py 使用 loadTestsFromModule，统计计划、执行、成功和五类异常结果。gate.py 校验进程结束状态与当轮唯一结构化记录，按 UTF-8 字节写入候选。普通缺失或无效记录 BLOCKED，超时 ERROR。诊断仍保存在轮次 feedback，有 4000 字符上限。
- 新增 __main__.py 和测试。Windows 可信 demo 与本地测试在工作目录继承 ACL，scratch.py 处理 Git 只读对象清理。内置 acceptance.py 改用命名临时 SQLite 文件，验收断言未动，套件摘要已变，旧报告须重新运行。Docker 和模型路径仍使用系统临时目录，在当前受限环境可能受同一权限问题影响。
- python -m unittest -v 退出 1，11 项中 10 项通过。test_repair_and_git 在真实本地 bare 仓库 git push 阶段退出 128，Git for Windows sh.exe 创建 signal pipe 遭 Win32 error 5。保留原集成测试，待普通 Windows 会话或 Linux CI 复验。拒绝发布用例直接通过 for-each-ref 核对本地仓库。
- python -m harness demo 退出 0，6951618a3cb6 为 BLOCKED → PASS。python -m harness demo --repairs 0 退出 1，33759266d2ec 为 BLOCKED。python -I . demo 也通过。中文空格路径、ZIP、换行、伪成功、提前退出、跳过等使用可信本地样例，超时与缺失报告使用进程替身。
- 同进程仍可篡改结果。未联调 Docker、真实模型、远端 GitLab 或部署。下一步先复验本地 Git 集成，再按 T02 拆分模型适配器、增加只读 doctor 与环境隔离测试。

## 2026-12-17 / T02 模型适配和 Windows 运行诊断

- 在 T01 工作区继续，未变更版本号。原 CLI 生成逻辑迁入 harness/adapters.py，离线 demo 使用 MockAdapter。新增 harness/doctor.py、配置选项与 tests/test_adapters.py。ZIP 诊断跳过示例解压。
- python -m unittest tests.test_adapters -v 退出 0，7 项通过。用替身覆盖 CLI 缺失、选项不兼容、中文空格路径、环境隔离、超时、无效或空响应、错误脱敏、失败不重试和多事件用量。真实模型、账号、Docker 与远端 GitLab 未联调。
- python -m harness doctor --model test-model 退出 1。Windows Python 3.14.4、Git 2.52.0、Codex 0.164.0 和所需参数通过，Docker 与镜像检查未通过。仅含入口与 harness 的 ZIP 诊断结果一致，工作目录没有新增文件。未验证真实模型可用性。T01 记录的系统临时目录权限仍可能影响真实调用。
- python -m harness demo 退出 0，07e0c9e12fa4 先拦截再通过。python -m harness demo --repairs 0 退出 1，6f392f0aa7b5 被拦截。
- python -m unittest -v 退出 1，18 项中 17 项通过。唯一错误仍为 test_repair_and_git，本地 git push 启动 sh.exe 创建信号管道时 Win32 error 5。未跳过该测试，需在允许该操作的环境复验。doctor 的 Git 版本检查不能保证推送可用。
- 下一项为 T03 运行状态、预算与恢复，尚未实现。

## 2026-12-17 / T03 运行状态、预算与恢复

- 在 T02 本地工作区迭代，未更改发行版本。新增 harness/state.py、tests/test_state.py。更新 CLI、适配器与 README。报告 schema_version=1，记录输入与策略摘要、任务和轮次 ID、耗时、重试和停止原因、用量来源。发布时新增需求摘要检查。
- SQLite 事务持久化本地任务状态。租约、修订号和所有者阻止并发接管与过期写入。demo 和 codex 支持 --resume，恢复前验证摘要，生成结果不明时停止。codex 可用 --max-tokens 做调用后预算检查。多事件只累加完整字段，未知金额保留 null。
- python -m unittest tests.test_state -v 退出 0，15 项通过。含真实子进程 os._exit(42)、模拟租约过期、重复恢复、旧进程写回、需求/套件/策略/候选变化、用量缺失与超额、评测分母和发布拦截。模型、计费和部分验收使用替身。
- python -m unittest -v 退出 1，33 项中 32 项通过。唯一错误仍为 test_repair_and_git，Git for Windows 的 sh.exe 建立信号管道遇 Win32 error 5，需在允许该操作的环境复验。
- python -m harness demo 退出 0（0de99f320da2，BLOCKED → PASS）。python -m harness demo --repairs 0 退出 1（d0549a02d87d，BLOCKED）。python -m harness demo --resume runs/38b4d25daae5 退出 0，改用 --repairs 0 后拒绝恢复，退出 2。
- python -m harness eval 读取 4 个新离线任务，排除 9 个旧报告。两次故意禁用修复，成功与修复率均 50%，首次通过率 0%。这些是流程验证样本，不代表模型表现。
- 未联调真实模型、Docker、远端 GitLab。令牌限额无法阻止单次调用超支，未实现货币硬预算、可信签名或远程恢复。下一项 T04 将接入质量扫描并先用假服务验证异常路径。

## 2026-12-17 / T04 本地质量门禁与扫描结果核对

- 接手时工作区已有 verify、publish 门禁、quality.py、scanners.py、probe.py 和 15 项质量测试。基线 48 项中 47 项通过。没有 .git，未更改版本号。
- 补充 SonarQube 分支最新分析 ID 和 revision 核对，拒绝缺少时区的提交时间。Docker 超时清理统一使用过滤 SONAR_TOKEN 的调用路径。补充替身测试及 README。
- python -m unittest tests.test_quality 退出 0，16 项通过。python -m harness demo 退出 0，72ca9166d598 为 BLOCKED → PASS。python -m unittest -v 退出 1，49 项中 48 项通过。test_repair_and_git 仍因 Git for Windows sh.exe 创建 signal pipe 遇 Win32 error 5，push 返回 128。
- 当前 PATH 缺少 docker、trivy、gitleaks、sonar-scanner。仅验证本地 Git 快照和模拟服务契约，未联调真实服务。下次在隔离环境核对扫描报告格式、分支分析接口和镜像执行，复验本地 bare 仓库推送。验证器仍为本地代码，尚无独立可信服务或签名。

## 2026-12-17 / T04 真实环境联调预检

- 新增 harness/live.py 和 tests/test_live.py，Windows 下解析 sonar-scanner 的批处理入口。python -m harness.live --live 退出 1，BLOCKED。真实 Git 根提交和字节比对通过，候选 SHA-256 为 801742b8cda92d6e28aed6522ad0069d5e11f897d63667792a4c99f7687cfc6a。
- python -m unittest tests.test_live -v 退出 0，5 项通过。仅随附的 fixed.py 和 broken.py 在本机 Python 子进程执行真实 SQLite 注册探针，分别通过和拦截。扫描服务使用替身。全量 python -m unittest -v 退出 1，54 项中 53 项通过，既有 test_repair_and_git 仍报 Win32 error 5。
- 缺少 Docker、Gitleaks、Trivy、sonar-scanner 和三项 SonarQube 环境变量。WSL 枚举被拒，GitHub 下载端点代理连接失败，系统临时目录写入受限。未上传代码、未运行真实扫描或验证 Docker 隔离。在具备上述工具、可写临时目录和获准上传示例的分支分析项目中重跑 --live。

## 2026-12-17 / T05 本地接收门禁第一阶段

- 新增 harness/receive.py、tests/test_receive.py，更新 README 和 .gitignore。签名端直接调用 T04 验证器。OpenSSL 签名与验签，SQLite 事务消耗授权，超时后可只读核对裸仓库分支。
- python -m unittest tests.test_receive -q 退出 0，4 项通过。外部扫描用替身。真实 git receive-pack --stateless-rpc 接收新对象包并调用 pre-receive，混合非法目标时整批拒绝，随后双分支授权更新成功。另覆盖篡改、授权缺失、错误仓库、套件和策略变化、过期、重复使用、事务回滚与目标核对。
- python -m unittest -v 退出 1，58 项中 57 项通过。原 test_repair_and_git 的 git push 仍遇 sh.exe signal pipe Win32 error 5。未跳过原测试。
- ssh-keygen 试验失败，odh-84c8cde86e844899be774ab146b23736 内有从未授权的临时 key 与空 key.pub，沙箱拒绝删除，已忽略 odh-*/。OpenSSL 测试目录已自动清理。
- 当前仍限单文件候选。T04 真实服务暂缓，正式发布门禁未修改。下一步补已有仓库 worktree 与功能分支基准绑定、独立签名端及 GitLab 隔离项目 MR 联调。授权消耗早于实际引用写入，reconcile 仅提供核对，尚未接入发布重试。

## 2026-12-17 / T05 已有项目、功能分支与 GitLab MR

- 新增 harness/mr.py、tests/test_mr.py。复用发布输入检查。quality.py 增加显式项目模式，仅允许 solution.py 单文件差异。receive.py 增加 v2 签名授权，区分新分支旧值和目标基准，服务端按 target_ref 核对。README 补充预览和提交条件。
- python -m harness.mr 对临时已有仓库与 runs/72ca9166d598 预览退出 0，清理后仅剩 main。python -m unittest tests.test_mr -q 退出 0，6 项通过。实际 Git worktree、OpenSSL、已有 main 的裸仓库接收钩子和增量对象包通过。模拟 GitLab HTTPS、扫描、推送超时及 MR 去重。未向外部项目推送。
- python -m unittest 退出 1，64 项中 63 项通过，唯一错误为已知 test_repair_and_git 的 signal pipe Win32 error 5。未联调真实 GitLab、Docker 和扫描器。后续需独立签名服务、受保护的授权传递及隔离 GitLab 验证，确认调用方权限和钩子部署范围，避免阻断普通分支。

## 2026-12-17 / T06 可信示例的本地测试交付演练

- 新增 harness/delivery.py、harness/demo_service.py、tests/test_delivery.py。harness/mr.py 的 Git 辅助函数支持读取原始字节。更新 README 和 GitLab CI 的演练及归档配置。
- 先验证 tests.test_delivery 在模块缺失时失败。再执行 python -m unittest -v，退出 1，71 项中 70 项通过，含全部 7 项交付测试。唯一错误仍为 test_repair_and_git 的 Git for Windows sh.exe signal pipe Win32 error 5。交付测试覆盖审批拒绝、合并复验失败、包篡改、启动失败、健康版本错误、重复事件和重复运行清理。
- python -m harness.delivery 退出 0，runs/f2da9c3ac374405daf173086464d481e/delivery.json 记录实际 Git 合并、复验、Python 包构建、运行摘要匹配、本机 HTTP 与 SQLite 并发验收，结果一真一假，两表各一行，清理完成。python -m harness demo 退出 0（fb0f4bde1d23，BLOCKED → PASS），python -m harness demo --repairs 0 退出 1（818ab9dba965，BLOCKED）。
- 仅限可信内置样例。审批为本地模拟，未运行真实 GitLab MR、Runner、Docker 镜像构建和扫描或外部部署。下一步在具备服务的隔离环境核对受保护 MR 审批、合并 SHA、镜像摘要与清理。生产环境不在范围内。

## 2026-12-18 / T07 注册原型、需求确认、契约和多文件补丁

- 先读 RESUME 和交接要求。工作区没有 .git，基线 70/71。新增 tests/test_prototype.py 后复现模块缺失。新增 example/prototype.json、harness/prototype.py、harness/browser.py、harness/registration.cjs，扩展 demo_service.py 表单与输入校验，更新 README。
- python -m harness.prototype 退出 0，runs/ff28f047a72d4ddcb38777b52364eefd/review.json 和 openapi.json 待人工确认。只接受固定手机号注册字段的 JSON，使用内置模板。测试中模拟确认，未代用户确认或发布。SHA-256 绑定原型、需求、契约与五文件内容，检查变更后拒绝旧确认。
- python -m unittest tests.test_prototype -v 退出 0，6 项通过。真实临时 Git 仓库应用补丁、核对文件摘要、运行生成的验收与 HTTP 服务均通过。python -m unittest -v 退出 1，77 项中 76 项通过，唯一错误仍为 test_repair_and_git 的 signal pipe Win32 error 5。python -m harness demo 退出 0（f8ce4e233137），--repairs 0 退出 1（e5d71cfd80b1），python -m harness.delivery 退出 0（a733372318a74f868ddfaf872d9b2507）。
- 通过进程级 NODE_PATH 使用本机 Codex Node 运行时提供的 Playwright 1.62.1。python -m harness.browser --api-only 退出 0。一次临时 port 文件访问被拒，重跑 HTTP 通过。完整命令指定本机 Edge 后启动报 spawn EPERM，退出 1，未验证浏览器页面交互。未安装依赖，未调用真实模型、Docker 或 GitLab。
- 下一步在允许启动浏览器的环境复验 UI，继续扩展原型类型与多文件审查。现有正式发布门禁不接收多文件补丁。

## 2026-12-18 / T07 已有项目补丁和浏览器验收增强

- 新增 harness/project.py 和 tests/test_project.py。临时 Git worktree 独立索引处理目标分支的注册模块五个文件，核对路径和类型，回放补丁验证树，确认前仅输出审核材料。测试保留原工作区改动、拒绝过期基准、篡改补丁和路径碰撞。真实 CLI 预览 runs/92c70356565e4a969d0a20a37567533c 仅用于临时样例仓库（已清理），4 个新增和 1 个修改。没有操作用户业务仓库。
- harness/browser.py 支持 --repo 和 --script-only，registration.cjs 增加窄屏、空值、网络错误、重试及请求数据检查。delivery.ready 对 Windows 端口文件短暂锁定做有界等待。README 已更新。
- 先复现新测试缺模块。python -m unittest tests.test_project -v 退出 0，5/5。python -m unittest -v 退出 1，81/82，唯一错误为 test_repair_and_git 旧有 Win32 signal pipe error 5。python -m harness demo 退出 0（e8a65ec8aa1d），禁用修复退出 1（94c0b4e606ef）。python -m harness.delivery 退出 0（163c1c1647f94be7b41832ec9e92c7e9），已清理。
- python -m harness.browser --script-only 退出 0，Node 24 执行真实页面脚本和 HTTP，DOM 和网络故障模拟。--api-only 使用进程 NODE_PATH 中的 Playwright 通过。完整命令使用 Chrome 启动失败 spawn EPERM，独立 Chrome 无头启动也在进程通信时报访问被拒。没有关闭沙箱，没有将 UI 标记通过。下次在允许启动浏览器的环境复验。多文件补丁未接入正式发布。

## 2026-12-18 / T07 项目级验收与 v3 多文件发布授权

- 新增 harness/project_gate.py 和 tests/test_project_gate.py。复用已确认的 Git 树、模块模板与浏览器验收，增加全项目语法检查、隔离项目测试、镜像及依赖扫描、模块扫描、受保护配置核对和 v3 接收校验。保留单文件入口。README 已更新。
- 本机命令实测使用合成临时 Git 仓库。草稿被拒（ca0e27e0602e482c90cfeb958b720879），测试确认样例 LOCAL_PASS（40bd102f21524254bbf8b337676cfe18），4 个 Python 文件通过语法检查。未代用户确认，未操作真实业务仓库。该样例的策略摘要仅对应当时的代码，正式审核需重跑。
- 先写测试复现模块缺失。首次签名路径遇 Windows 系统临时目录权限限制，改在测试边界替代外部服务，修复测试令牌格式。python -m unittest tests.test_project_gate -v 最终退出 0，7/7。真实 Git 对象包、OpenSSL 签名验签、裸仓库 pre-receive 和 SQLite 重放拦截通过，数据库外的 Docker、扫描和浏览器调用使用替身。没有真实外部发布。
- python -m unittest -v 退出 1，88/89。唯一错误为 test_repair_and_git 既有 Win32 signal pipe error 5。python -m harness demo 退出 0（2df2d6f0bd12），--repairs 0 退出 1（d6490e893873），python -m harness.delivery 退出 0（b216b7b8826948d18bd89c6f3bc0a09e）。全量后收紧 Trivy 结果校验，增强裸仓库接收测试，再跑专项通过。
- 待在隔离环境复验 Docker、Trivy、Gitleaks、SonarQube 和 Playwright UI。未部署独立审批与签名服务，未将 v3 授权接入远端推送或 MR。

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
