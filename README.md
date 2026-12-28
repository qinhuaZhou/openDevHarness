# OpenDevHarness · 0.1.0

OpenDevHarness 是一个 Python 教学项目。可以离线演练代码修复、审核注册模块的多文件补丁、验证 Git 接收门禁及本地交付。真实模型、扫描服务和 GitLab 需单独配置。默认演示不联网、不推送。

[中文上手](docs/QUICKSTART.zh-CN.md) · [English quick start](docs/QUICKSTART.en.md) · [依赖清单](docs/DEPENDENCIES.md)

## 1　Windows 本地演示

用 Python 3.11 或 3.12。将压缩包解压到 F 盘根目录，进入 openDevHarness。双击 demo.cmd 或在 PowerShell 执行以下命令。没有 py 启动器时可用 python。

~~~powershell
Set-Location F:\openDevHarness
py -3 -m harness demo
~~~

无需安装 Python 第三方包。第一轮 BLOCKED，第二轮 PASS。查看终端打印的 runs 目录内的 report.json、round-0.py 和 round-1.py。第一轮并发请求各自写入一行，账户表和事件表均出现重复。第二轮通过数据库唯一约束和事务保证仅成功一次。

demo 顺序读取 example/broken.py 和 fixed.py，不调用模型。它直接在主机执行随附示例，只用于可信的原版文件。不要用它运行外部代码。下面第一条命令故意禁止修复，应返回 1。第二条需要 Git，测试只操作临时本地仓库。

~~~powershell
py -3 -m harness demo --repairs 0
py -3 -m unittest -v
~~~

Windows 本地演示的裸仓库集成测试直接调用 git receive-pack --stateless-rpc，避免 Git for Windows 在受限会话启动 sh.exe 失败。只允许新建候选引用，检查完整接收响应和最终提交，保留 pre-receive。外部提交继续使用 git push，测试通过不代表本机 SSH 推送可用。

## 一条命令演练多文件交付

~~~powershell
python -m harness.rehearsal
python -m harness.console
~~~

需要 Python、Git 和 Node.js。演练仅使用内置 Markdown 样例和一次性空白仓库。模拟确认后，执行项目验收、表单脚本、MR 预览、真实本地合并、合并树复核、打包和 HTTP 并发验收，随后清理临时仓库和服务。只保留 runs/<编号>/delivery.json。报告标记 approval=simulated 和 published=false。不会确认已有草稿、签名、创建远程分支或上传源码。

## 联调前预检

~~~powershell
python -m harness.preflight --stage offline_project
python -m harness.preflight --exercise
~~~

默认仅检查本机依赖和选项。--exercise 额外尝试本机内置表单脚本、Playwright HTTP 和可用浏览器的 UI 测试。--stage 限定探测范围。某项缺失或执行失败返回 1。AVAILABLE 表示本地检查通过，网络、GitLab 项目权限、签名配置、服务和真实模型调用仍须另行验证。预检不会签名、上传代码或推送分支。

运行 `python -B -m harness.preflight --stage browser --exercise` 时，`exercises` 仅列出实际执行的检查，`exercise_failures` 仅列出失败项及固定原因码。例如 `browser_permission_denied` 表示浏览器启动被拒，`browser_launch_timeout` 表示启动超时，`check_failed` 表示未分类失败。可在允许启动浏览器的环境用 `python -B -m harness.browser` 查看直接输出。预检对子进程使用环境变量白名单，保留 NODE_PATH、ODH_BROWSER 和 PLAYWRIGHT_BROWSERS_PATH，不转发 NODE_OPTIONS 或模型凭证。仅使用可信模块和浏览器路径。

## 2　使用 Codex 生成代码

需要已登录的 Codex CLI（支持 exec、--ignore-user-config、--json、-o）、运行 Linux 容器的 Docker 以及可用的模型服务。此模式会将需求、上一轮代码和测试日志发送给模型，可能产生费用。仅使用可以发送的脱敏资料。先拉取镜像，缺少镜像时验证失败，不降级到主机运行。

~~~powershell
docker pull python:3.12-slim
py -3 -m harness codex --case example --repairs 3 --timeout 180
~~~

自定义任务只需在新的目录中提供 UTF-8 requirement.md 和独立的 acceptance.py。参照 example 导入 solution.py，使用 unittest.main(verbosity=2) 运行至少一项测试，不允许跳过测试。仅支持标准库、单文件、离线测试。将 --case 指向新目录。验收脚本不作为提示词发送，失败日志中可能包含测试片段。每轮把测试结果和源代码传回 Codex，最多首次生成加 3 次修复。--timeout 为单次模型命令的秒数，测试超时 25 秒。usage 为 CLI 提供的用量，缺失时为 null。这里没有费用硬上限。

## 3　推送到自建 GitLab 的独立候选仓库

当前工作区的 publish 已启用 T04 门禁，仅支持下文的注册示例契约。请先配置扫描工具和服务。

准备一个专用于存放候选文件的空项目。将下方两个占位值替换成实际任务目录和 Git 地址。请使用 SSH 或凭据管理器，不要将令牌写入地址。

~~~powershell
py -3 -m harness publish runs/<任务ID> git@gitlab.example.org:lab/candidates.git --case example
~~~

发布时重新核对候选和验收套件 SHA-256，并在 Docker 中复验。随后在临时仓库创建只含 solution.py 的独立根提交，推送到 candidate/<摘要前16位>，不强推。不适用于在现有项目分支上提交变更。相同候选重复推送可能因历史不同被拒绝。根目录 .gitlab-ci.yml 用于 Harness 自身的单元测试与离线示例，须配置支持容器镜像的 Runner。候选仓库不会继承此流水线。

## 4　实现边界

- harness/__main__.py 管理轮次、模型适配、报告与发布。harness/gate.py 检查语法、裸 except、超过 50 行的函数、直接调用 eval 或 exec，并执行验收测试。规则未覆盖所有代码坏味道。
- Docker 容器禁网、只读挂载、非 root，限制 CPU、内存和进程数。Codex CLI 本身在主机只读模式运行。候选与测试仍共用解释器，输出可能被伪造。请仅在隔离的开发机器上使用可信任务，不用于不可信多租户服务。不要给模型环境注入发布凭证。
- 报告保存在本地，可能包含敏感日志。普通报告没有签名。接收端需部署 pre-receive 并独立管理公钥、审批和授权，才能约束其他 Git 客户端。请勿仅依赖客户端检查。
- 已有本地接收钩子、GitLab MR 接口、注册原型和本地交付演练。真实服务联调、独立签名服务、Runner 镜像部署和全路径访问控制仍待验证。

## T01 工作区更新（未发布）

可执行 python -I . demo 或 python app.zip demo。ZIP 根目录需包含 __main__.py、harness 和 example。在可信可写目录运行，Windows 离线演示临时文件继承该目录权限。

验收脚本应在模块顶层定义 unittest.TestCase 和 test_* 方法。直接执行入口请用 if __name__ == "__main__": 保护 unittest.main(verbosity=2)。门禁导入 acceptance 后使用 unittest.defaultTestLoader.loadTestsFromModule 发现测试。仅在主入口中动态定义的测试无法发现。计划、运行与成功数必须相等且大于零，失败、错误、跳过、预期失败和意外成功均须为零。进程须正常退出且返回唯一有效的当轮结构化记录。终端 OK 文本无法单独放行。候选与运行器共享解释器，恶意代码仍可伪造结果。

## T02 模型适配与诊断（未发布）

执行 python -m harness doctor 检查 Python 3.11+、当前目录访问权限、Git、Codex CLI 及所需参数、Docker 和本地镜像。返回 JSON，全部通过退出 0，检查未通过退出 1，配置错误退出 2。诊断只调用版本、帮助和镜像查询命令，不拉取镜像、修改配置、发起模型请求或验证登录。第三方 CLI 可能自行维护缓存。目录权限检查不保证可创建受限临时目录。

~~~powershell
python -m harness doctor
python -m harness doctor --codex-home "D:\Agent Profiles\GPT" --model MODEL_NAME --use-user-config
~~~

把示例路径和 MODEL_NAME 换成已有的独立目录和实际模型名。codex 子命令接受同样三个参数。默认附加 --ignore-user-config。只有显式传入 --use-user-config 和 --codex-home 才允许 CLI 加载该目录的用户配置。仅指定模型名不会切换供应商。未指定目录时继承现有 CODEX_HOME。指定目录只影响子进程，其他环境变量、系统策略和凭证存储仍可能共享。使用前请核对供应商和授权范围。程序通过 PATH 查找 codex，不依赖 PowerShell 函数。

harness/adapters.py 提供 Adapter、CodexAdapter 和离线 MockAdapter。模型失败不会切换供应商。报告汇总各 turn.completed 的已知非负整数 token 字段，缺失时为 null。原始 CLI 错误不会写入报告。候选代码和验收日志仍可能含敏感数据。

## T03 本地检查点、预算与评测（未发布）

demo、codex 和 claude 可追加 `--max-seconds 1800` 控制任务时间，包含检查点恢复前的等待时间。剩余时间会限制后续模型和验收进程，清理与本地文件操作仍可能额外耗时。可选 `--stop-repeated` 在连续两轮源码摘要和归一化失败信息都相同时提前停止。默认保留原有重试次数策略。

报告和下一轮反馈会过滤部分常见凭证、带口令的网址以及本机用户路径。过滤是尽力处理，不能替代敏感信息审核。任务目录仍含原始候选和可能敏感的测试结果，须限制访问。

~~~powershell
python -m harness demo
python -m harness demo --resume runs/<任务ID>
python -m harness codex --case example --repairs 2 --max-tokens 12000
python -m harness codex --case example --repairs 2 --max-tokens 12000 --resume runs/<任务ID>
python -m harness eval runs
~~~

将占位符换成首次运行打印的任务目录名。codex 可能产生费用。恢复时沿用原子命令、任务输入、模型选项、超时及预算。旧任务没有 checkpoint.sqlite 时无法恢复。

- 每个任务以 SQLite 单行事务保存状态和租约，report.json 是可重新导出的快照。报告 schema_version 为 1，包含任务与轮次 ID、需求和套件 SHA-256、策略摘要、重试原因、用量来源及耗时（含中断等待）。检查点与候选文件均须保留。不要共享含敏感内容的 runs 目录。
- 普通任务租约为单次生成超时加 60 秒，联合生成任务加 180 秒，每次写入续期。进程异常退出后待租约过期再恢复。修复前持久化 READY，恢复会核对阶段、已用轮次和 Token 总量。版本或所有者不匹配时拒绝旧进程写回。仅在可信本地目录使用，摘要和租约不防有权修改数据库的攻击者。
- 恢复会检查输入、策略、已记录候选和现存导出文件。已保存的候选重新验收，已结束任务直接返回原结论。模型调用中断且结果不明时停止为 ERROR，避免重复计费。离线示例可重新生成。外部服务、镜像标签实际指向和系统配置变化无法完全由本地摘要感知。
- --max-tokens 是可选的累计输入加输出用量限额。每次模型返回后检查，恰好达到限额仍可验收，禁止继续生成。超额或缺少完整用量时停止。单次调用可能超额，无法保证预付费硬上限。只合计每条完成事件都有的有效字段，缓存与推理明细不重复相加。未配置价格，cost 为 null，不能当作零费用。
- eval 分开统计 demo 与 codex。成功率和首次通过率以已结束任务数为分母，含环境错误。修复率以首轮 BLOCKED 任务数为分母，零分母为 null。旧版、未结束或无法解析的报告计入 excluded。评测读取本地报告，未验证签名或人工干预。

## T04 本地提交验证（未发布）

在源码根目录执行 `python -m harness.live` 可预检环境。它创建临时 Git 根提交，核对随附 example/fixed.py 的提交字节，检查命令、环境变量和本地镜像。READY 仅表示预检通过，尚未验证服务权限、扫描结果或容器执行。

确认下方工具和隔离测试项目已配置，并允许上传示例后，执行 `python -m harness.live --live`。该命令使用固定分支 candidate/t04-smoke，在 SonarQube 留下分析记录，不推送 Git。请避免同一项目并发联调。只有四项检查全部通过且提交未变时才输出 PASS 和 receipt。缺少前置条件时返回 BLOCKED，执行异常返回 ERROR，二者退出码均为 1。报告只列配置是否存在，不输出令牌和外部命令日志。

在可信环境中安装 Git、Docker、Gitleaks、Trivy 和 sonar-scanner，准备 python:3.12-slim 镜像。设置 SONAR_HOST_URL（HTTPS）、ODH_SONAR_PROJECT 和 SONAR_TOKEN。通过安全的环境配置提供令牌。扫描器会将候选源码提交到指定的 SonarQube 服务，Trivy 可能联网更新漏洞库。仅对允许上传的代码使用 verify 和 publish。

验证已有候选仓库时，当前分支的提交树必须只包含普通文件 solution.py。以下示例用于 SHA-1 根提交，普通提交需将全零值换成预期的唯一父提交完整 SHA。

~~~powershell
python -m harness verify .\candidate-repo --ref refs/heads/candidate/demo --base ('0' * 40)
~~~

验证读取 Git 提交中的字节，忽略工作区未提交的修改。Gitleaks 检查源码，Trivy 检查容器镜像的高危和严重漏洞。SonarQube 必须支持分支分析，指定分支最新分析的 key 和 revision 必须匹配本次任务和提交。Docker 内的 probe.py 收集注册结果，主机检查返回数据。探针与候选共用解释器，观察值仍可能被伪造。

通过后输出有效期最多 300 秒的 JSON 记录。记录没有签名，publish 会独立重验。缺少工具、服务异常、分支变化、扫描失败或结果过期都会阻止发布。离线 demo 不会调用这些服务。

## T05 本地 Git 接收门禁原型（未发布）

执行 `python -m unittest tests.test_receive -v`。需要 Git 和 OpenSSL，Windows 可使用 Git 自带的 mingw64/bin/openssl.exe。测试生成临时 EC 密钥，模拟四项外部扫描，实际执行签名、验签、SQLite 防重放和 Git receive-pack。测试通过标准输入传入对象包与原子更新请求，不访问网络。

- 可信签名端调用 harness.receive.issue，先执行 T04 验证，再签发绑定仓库、分支、旧新提交、树、套件、策略、时间窗和唯一编号的授权。仅允许 candidate/ 下的单级分支。每个新提交同时只保存一份授权。
- 测试钩子在裸仓库中调用 `python -m harness.receive <受保护目录>`。目录内的 config.json 包含 repository、suite、policy，public.pem 为验签公钥，grants/ 存放按新提交编号命名的 .json 与 .sig。目录必须独立于推送内容，每仓库单独配置。签名私钥须由独立签名端保管。
- 任意一条更新不合规就拒绝整批。接收端仅允许根提交新分支或以旧提交为唯一父提交的更新。拒绝删除、标签、合并和跨多提交更新。测试请求启用了 Git atomic，钩子本身不能保证后续引用写入全部成功。
- used.sqlite 在 Git 最终更新引用前消耗授权。若传输超时，reconcile 可在可信裸仓库核对目标引用。DELIVERED 表示已到达，UNCONFIRMED 和 CONFLICT 都需进一步核查，不能盲目重推。

当前仅在临时裸仓库安装测试钩子。原 publish 仍面向独立候选仓库。测试用的同进程签名和本地文件传递不提供生产环境的身份隔离。

## T05 已有项目与 GitLab MR（隔离测试版）

在源码根目录运行。将路径换成可信的已有 Git 项目和通过验收的任务目录。项目必须已有本地目标分支。默认只在本地预览，不调用 GitLab、扫描器或 Docker。

~~~powershell
python -m harness.mr F:\lab\sample runs\72ca9166d598 --target main
python -m unittest tests.test_mr -v
~~~

PREVIEW 输出目标基准、候选分支、提交、树和文件摘要。工具在临时 worktree 的索引中读取目标提交，替换或新增根目录 solution.py，保留其他已提交内容，不带入原工作区的暂存和未暂存改动。只允许这一项差异，验收和扫描仍针对注册示例及其运行镜像，不代表全项目测试。分支名由基准和文件摘要生成，提交沿用基准时间以便重试得到相同 SHA。正常退出时删除临时 worktree 和本次创建的本地分支。不要将预览当作发布通过记录。

### 提交到隔离 GitLab 项目

先由管理员在专用候选接收端部署 pre-receive，保留 Git 接收时的隔离对象环境。接收端 config.json 的 repository 填 GitLab 数字项目 ID 的字符串形式，增加 target_ref（如 refs/heads/main），并提供可信 suite 和 policy 摘要。代码升级后需重新核定摘要。此模式只放行新候选分支，要求其唯一父提交为目标分支当前提交。直接全局安装会阻止普通分支推送及合并。仅在隔离项目使用。

提交端需要与接收端共享受保护的 grants 目录，私钥和令牌文件放在仓库之外，令牌文件仅含 GitLab API 令牌。使用已配置 SSH 凭据的可信发布环境，origin 必须只有一个推送地址，且与项目 API 返回的 SSH 地址一致。提交前同步本地目标分支，准备 T04 所需工具和服务。以下命令会向 SonarQube 发送源码、向 GitLab 推送分支并创建或复用 MR，不会自动合并。

~~~powershell
python -m harness.mr F:\lab\sample runs\72ca9166d598 --target main --submit `
  --server https://gitlab.example.org --project 7 `
  --token-file F:\protected\api.token --key F:\protected\signer.pem `
  --grants F:\protected\grants
~~~

提交模式重新执行 Docker 验收与 T04 门禁。若远端候选已是预期提交则跳过推送，其他提交一律停止。推送超时后查远端 SHA，创建 MR 响应丢失后按源分支和目标分支查询，核对双方项目 ID、状态和 SHA。输出 OPENED 与项目内 iid。若 MR 创建期间分支发生变化，先检查现有 MR 再处理，不自动删除远端内容。真实 GitLab 及独立签名服务尚未联调。

## T06 本地测试交付演练

在可信源码目录执行以下命令。需要 Git、Python 和可用的本机回环端口。演练直接在主机运行随附的 example/fixed.py、验收套件和 HTTP 示例服务，仅限可信原版文件。

~~~powershell
python -m harness.delivery
python -m unittest tests.test_delivery -v
~~~

1. 在临时 Git 仓库准备候选分支并运行验收。本地模拟审批，实际创建双亲合并提交。
2. 核对合并提交的父提交、树和 solution.py 原始字节，重新验收后构建可重复的 Python 可执行压缩包。
3. 按 SHA-256 校验压缩包，启动只监听 127.0.0.1 随机端口的临时服务。核对健康状态、SQLite 表和运行包摘要。
4. 通过 HTTP 验证未认证注册被拒绝，并发注册同一手机号仅成功一次，账户和开户事件各出现一次。
5. 关闭服务并清理临时仓库、数据库和压缩包。每次运行使用独立目录，结果保存在 runs/<运行编号>/delivery.json。成功退出码为 0，检查失败为 1。失败时查看 failed_step、error 和 cleaned。

本流程不接收外部候选，不调用真实 GitLab，也不构建或部署 Docker 镜像。包摘要用于核对版本，无法替代可信签名。演练不提供正式发布授权。GitLab CI 配置已添加演练及报告归档，需在允许回环通信的 Runner 上验证。

## T07 从注册原型到可测试补丁

在源码根目录执行 `python -m harness.prototype`，也可在命令后指定自己的 UTF-8 JSON 文件。参照 example/prototype.json 修改标题、按钮和字段标签。当前仅支持依次包含 phone/tel 和 verified/checkbox 的注册表单，固定提交到 POST /register。验证状态由本机复选框模拟，演练只用虚构号码。

第一次运行只生成 runs/<编号>/review.json 和 openapi.json。核对需求、字段、行为、OpenAPI 3.0.3 契约以及文件摘要。若同意该版本，将命令打印的完整 SHA-256 填入下方命令。自定义原型在两次调用时使用同一个文件路径。

~~~powershell
python -m harness.prototype --confirm <已核对的完整摘要>
~~~

工具重新计算摘要，一旦原型、需求、接口或生成内容改变就拒绝旧确认。通过后在新目录写入 CONFIRMED 记录和 project.patch。确认仅表示本地显式选择，不能证明审批人身份。补丁使用随附模板创建 index.html、__main__.py、solution.py、acceptance.py 和 openapi.json，适用于空项目。请勿将补丁直接应用到 Harness 源码目录。此流程不执行外部生成代码，不改变单文件发布门禁。

### 本地审核页

~~~powershell
python -m harness.review_page runs\<原型草稿编号>
python -m harness.review_page runs\<项目草稿编号> --repo F:\lab\sample
~~~

在当前导出目录生成 review.html。此页包含原始需求、验收标准、接口契约和源码差异，请单独保管。展开各文件检查内容。命令会重建并核对审核数据，不执行候选脚本，不改变确认状态。项目分支前移后需要重新生成草稿。旧 HTML 只是历史快照，不能用于验签。

### T07 第六阶段 Markdown 注册需求

~~~powershell
python -m harness.prototype example/registration.md
python -m harness.project F:\lab\sample --prototype example/registration.md
~~~

以 example/registration.md 为模板。可修改标题、背景和三个表单文案。背景仅供人工阅读，业务规则限示例的三条验收标准。未知、重复或缺失的规则会被拒绝。review.json 保存原文、摘要、表单和每条标准对应的测试。人工审核后在同一条命令追加 --confirm <草稿完整摘要>。原文变化包括换行变化均需重新确认。后续复验使用确认时封存的原文，不跟踪外部 Markdown 文件的变化。

### 验收

~~~powershell
python -m unittest tests.test_prototype -v
python -m harness.browser --api-only
python -m harness.browser
python -m harness.browser runs/<已确认的编号>
~~~

单元测试使用 Git 在独立临时仓库应用补丁，逐文件核对摘要并执行验收和真实 HTTP 测试。后面三条命令需要 Node.js 能加载 playwright 包。完整 UI 流程还需要可启动的 Chromium，或设置 ODH_BROWSER 指向本机兼容的浏览器可执行文件。可用 `npm install --no-save --package-lock=false playwright` 和 `npx playwright install chromium` 准备独立测试环境。

不传目录时仅演练内置示例。传目录时将重新生成预期文件，并核对已确认的记录、契约和补丁，再将可信模板写到临时目录运行。服务仅监听 127.0.0.1。HTTP PASS 只覆盖接口，完整浏览器验收还须看到 UI PASS 并以 0 退出。UI 检查包括未验证、首次成功、重复注册和持久化记录核对。

### T07 已有 Git 项目的多文件变更

以下命令只在可信的本地 Git 仓库上运行。示例假设仓库位于 F:\lab\sample，目标本地分支为 main。没有指定 --prefix 时使用 apps/registration。可用 --prototype 指定自定义的注册 JSON 文件。

~~~powershell
python -m harness.project F:\lab\sample --target main --prefix apps/registration
~~~

输出目录包含 review.json、openapi.json 和按行保存的 preview.json。A 表示新增，M 表示替换。请核对差异，特别是已有文件中会被覆盖的自定义内容。预览可能包含原项目源码，请将 runs 目录保留在本机。确认后将下方占位符替换为审核过的完整摘要，并保持原有命令参数一致。

~~~powershell
python -m harness.project F:\lab\sample --target main --prefix apps/registration --confirm <完整摘要>
python -m harness.browser runs/<确认后的编号> --repo F:\lab\sample --script-only
python -m harness.browser runs/<确认后的编号> --repo F:\lab\sample
~~~

- 只处理目标分支已提交的内容。临时 worktree 采用独立索引，生成 Git 对象并回放补丁，核对完整树和五个模块文件。不会移动原分支或改写原工作区和暂存区。临时 worktree 会清理，Git 对象可能留在对象库中。
- 范围为指定子目录中的 index.html、__main__.py、solution.py、acceptance.py 和 openapi.json。仅允许新增或替换普通非可执行文件。拒绝目录层级冲突、大小写冲突、符号链接和路径穿越。原型仍限手机号注册场景。
- 确认后导出 project.patch。目标基准、路径、补丁、原型和生成文件都绑定到摘要。目标分支发生变化后重新预览。验收时再核对补丁，并在临时目录运行对应的可信模板。其他项目代码不参与运行。此流程不自动应用补丁、提交代码或发起 MR。
- 可在基于相同提交的干净工作区用 git apply --check 和补丁绝对路径检查适用性。原工作区的本地未提交改动可能导致冲突。请勿将多文件补丁传给单文件 publish 或 mr。

### T07 导入静态 HTML 原型

~~~powershell
python -m harness.prototype example/registration.html
python -m harness.project F:\lab\sample --prototype example/registration.html
~~~

支持 UTF-8 的 .html 或 .htm 文件，最大 64 KiB。只提取单个 h1、手机号和验证勾选框的关联标签、提交按钮文案。字段约束见示例。原型中的布局和脚本不进入生成模板。原文纳入本地审核摘要，联合生成时只将提取后的表单与可信业务要求和契约传给模型。仍需人工核对审核单。导入不会执行原型脚本或请求外部资源。

### T07 将模型实现纳入多文件审核

~~~powershell
python -m harness.project F:\lab\sample --prototype example/registration.md --candidate runs\<Codex任务编号>
~~~

只导入内置注册需求和套件对应的 Codex 或 Claude Code 成功任务。审核草稿封存任务编号、源码和补丁摘要，重新确认时使用相同参数并附加 --confirm <完整摘要>。本地任务报告只能用于筛选输入，不能代替独立验收。普通任务只提供 solution.py，页面由已审核的表单描述渲染。联合生成任务同时提供页面。导出包含源码和需求，应按项目权限保管。

含模型实现的项目禁止使用主机版 browser 和默认主机交付，合并后复验必须指定 project_delivery 的 --isolated。project_gate 的本地检查也要求 Docker。验收端与发布端需要设置相同的 ODH_UI_IMAGE（完整 sha256 镜像 ID）。由管理员预置可信 Linux 镜像，提供 python、node、可从 /app 加载的 playwright 和支持非 root 沙箱的 Chromium，浏览器依赖预先安装，容器无需联网。UI 测试使用只读挂载、禁网、临时 /tmp 和容器回环地址。签名模式增加 UI 镜像依赖扫描和完整页面测试。镜像缺失或无法启动时拦截。当前环境未实测该镜像。

### T07 前后端联合生成和修复

使用已经人工确认的独立原型目录作为 --brief。该目录由 harness.prototype 生成，不能替换成项目导出目录。仅限内置注册需求。模型会收到需求、表单、接口契约和前轮生成结果，可能产生费用。审批人须先确认这些输入可以交给选定的模型。

~~~powershell
python -m harness codex --brief runs\<确认原型编号> --max-tokens 30000 --repairs 1
python -m harness.project F:\lab\sample --prototype example/registration.md --candidate runs\<成功的双文件任务编号>
~~~

第一条命令也可选用 claude。生成前检查已确认原型和本地两种 Docker 镜像。模型只能给出 solution.py 与 index.html，每个文件最多 256 KiB。服务入口、契约和验收仍由可信模板提供。先在 Docker 验收后端，随后在隔离 UI 镜像中验证真实表单。格式不合规、后端或表单失败会进入预算内修复。预算不足或基础设施错误会终止任务。

成功输出 pair.json，不在主机生成可直接打开的网页。--resume 要求原型、镜像、工具策略和轮次内容保持一致。项目导入时需使用相同原型，确认新的项目补丁后再进行项目门禁。此路径不能使用单文件 publish 或主机 browser。真实模型和隔离浏览器环境仍需联调。

### T07 表单交互与浏览器测试

~~~powershell
python -m harness.browser --script-only
python -m harness.browser --api-only
python -m harness.browser
~~~

- --script-only 需要 Node.js 18 或以上版本，无需 Playwright。脚本从临时本机服务读取真实页面，模拟表单 DOM 与一次网络中断，执行内联提交逻辑，核对按钮状态、提示、重试、HTTP 和数据库记录。此模式无法检查真实排版、浏览器事件或原生表单校验。
- --api-only 使用 Playwright HTTP 客户端验证请求类型、注册结果和数据库记录。
- 完整模式增加窄屏横向溢出、空号码校验、网络失败恢复、请求体、响应、注册提示、宽屏按钮可见性及页面脚本异常检查。浏览器若无法启动，命令返回非零，不降级为通过。
- 三种模式均可在命令中添加已确认目录。已有仓库的导出还需 --repo。请保持 Node 依赖可用，并在允许浏览器子进程和进程通信的环境运行完整验收。

### T07 项目级验收与多文件发布授权

对上一步确认的已有项目导出运行本地检查。需要 Python、Git 和 Node.js 18 或以上。命令中的目录应替换为实际路径。

~~~powershell
python -m harness.project_gate F:\lab\sample runs\<已确认的项目编号>
python -m unittest tests.test_project_gate -v
~~~

结果保存在 runs/<新编号>/gate.json，steps 列出已完成的检查。草稿、补丁不匹配、目标分支变化或检查错误返回 BLOCKED，退出码为 1。本地流程核对完整 Git 树，在临时目录检查所有 .py 文件语法，运行可信模板的注册验收和模拟 DOM 表单测试。LOCAL_PASS 退出码为 0，仅供本机审查。它不运行已有项目的测试代码，不签名，也不能作为发布凭证。

快照使用 Git 原始字节，最多 5000 个文件、合计 64 MiB。遇到符号链接、子模块、路径冲突或不支持的文件类型会停止。当前只面向可信本地仓库、标准库 Python 项目及 T07 的五文件注册模块。未提交的本地修改不参与检查。

#### 受保护环境中的签名模式

本地报告中的 approval_template 仅供核对。由独立审批人复核仓库、目标分支、基准 SHA、完整树、目录、审核摘要、验收套件和策略摘要，将 repository 占位符替换为实际项目 ID 字符串，并把批准后的对象作为配置文件。签名端和接收端必须从受保护位置读取同一批准配置。生成模板和管理审批配置是两项独立操作。候选提交者不应拥有审批配置、签名密钥或授权目录的写权限。配置中的 review 字段启用 v3，使用独立候选接收仓库，避免影响现有 v1/v2 策略。

下列命令只在已配置测试服务的隔离签名端执行。会将注册模块发送给 SonarQube，并可能联网更新漏洞库。

~~~powershell
python -m harness.project_gate F:\lab\sample runs\<已确认的项目编号> --authorize `
  --config F:\protected\config.json --key F:\protected\signer.pem --grants F:\protected\grants
~~~

- 模块验收、项目测试和注册探针使用同一 Docker 镜像 ID。容器禁网、非 root、只读挂载，项目测试按 unittest 默认发现规则从根目录加载 test*.py。无测试、跳过、失败、异常或缺少结构化结果均拦截。镜像不自动安装额外依赖。
- Trivy 检查镜像和完整项目依赖，Gitleaks 扫描本次提交的完整文件树，SonarQube 检查注册模块。完整 Playwright 流程必须通过。缺少服务时不允许用本地测试替代。
- [Gitleaks](https://github.com/gitleaks/gitleaks) 使用独立目录中的默认规则配置、空忽略文件并忽略源码中的放行注释。[Trivy 文件系统扫描](https://trivy.dev/docs/latest/references/configuration/cli/trivy_filesystem/) 也在独立目录运行，显式传入空忽略文件。项目快照只含本次提交的文件，不检查整个 Git 历史。不支持这些选项的旧版工具会阻断流程。
- 全部通过并再次核对审批、基准和时限后返回 AUTHORIZED。签名绑定 v3 候选提交、分支、审核目标及完整树。授权从检查开始最多有效 300 秒。接收端 pre-receive 按受保护配置核验目标分支当前提交、父提交和文件树，使用 SQLite 拒绝重放。
- 命令生成本地 Git 提交对象和签名文件，不移动分支、不推送、不创建 MR。发布服务需在有效期内将 grant.new 指向的提交发送到 grant.ref。此处尚未对接真实 GitLab。签名端与审批端的操作系统权限隔离由部署方提供。项目测试与测试运行器共用解释器，仅供受控项目使用。

### T07 第四阶段 多文件 GitLab 合并请求

在可信发布端使用已确认的项目目录。默认仅重建候选对象并输出 PREVIEW，不联网，不移动本地分支。与签名端使用相同版本的代码和 Git 提交配置。升级后重新生成审核配置并签发授权。

~~~powershell
python -m harness.project_mr F:\lab\sample runs\<已确认的项目编号>
~~~

发布端从受保护的只读目录读取 config.json、public.pem、grants/<提交 SHA>.json 和对应的 .sig。另由管理员在该目录配置 destination.json，将项目 ID 限定到获准访问的 GitLab 实例和 SSH 地址。接收端使用相同审批、签名和公钥，并启用 pre-receive。发布端无需签名私钥。下面的地址仅为占位示例。

~~~json
{"server":"https://gitlab.invalid","project":7,"ssh_url_to_repo":"git@gitlab.invalid:lab/sample.git"}
~~~

推送前可以只检查本地授权，不需要 GitLab 令牌。GRANT_VALID 表示当时的签名、审批、目标分支和 SSH 配置相符，不代表远端已接收。

~~~powershell
python -m harness.project_mr F:\lab\sample runs\<已确认的项目编号> --check-grant --protected F:\publisher\approved
~~~

仅在获准向隔离项目提交时执行下列命令。令牌文件放在仓库外。确认 origin 只有一个 SSH 推送地址，与管理员配置、GitLab API 返回值一致。

~~~powershell
python -m harness.project_mr F:\lab\sample runs\<已确认的项目编号> --submit `
  --protected F:\publisher\approved --token-file F:\publisher\token
~~~

签名、目标基准和候选分支检查通过后，仅允许创建指定的新分支。推送超时后按远端提交核对。相同提交可复用分支和已打开的 MR，成功输出 OPENED 和 iid。失败退出码 2，远端可能已有分支或 MR，先核对再重试。过期需重新验收签名。此命令不合并、不部署，不读取 gate.json 作为授权。

签名端与发布端需使用相同的 SONAR_HOST_URL 和 ODH_SONAR_PROJECT，两项均参与策略摘要。发布端验签无需 SONAR_TOKEN。

### 只读核验 GitLab 已合并的 MR

接收端在消费 v3 授权的同一事务中保存签名原文、签名和消费时间。历史审计使用 used.sqlite 中的这份证据。对同一提交再次签名不会覆盖旧接收记录。旧版只含 nonce 的数据库缺少签名证据，不能用于此审计。

在可信审计环境保存该 MR 的签名、公钥、config.json、destination.json 和接收端 used.sqlite 一致性快照。保留原签名版本所用策略与环境。另由管理员在相同目录提供 approval.json，指定一个必须满足的普通审批规则、最少票数及获准审批的用户 ID。下列内容为演示值。

~~~json
{"rule":"QA","minimum":2,"approvers":[5,6,7]}
~~~

~~~powershell
python -m harness.project_audit F:\lab\sample runs\<已确认的项目编号> <合并提交SHA> `
  --iid 20 --protected F:\audit\approved --token-file F:\audit\read-token
~~~

只向受保护配置中的服务器发送 GET。核对本地合并父提交和完整树、v3 签名、授权消费记录、项目地址、源与目标分支、候选 SHA、成功的候选流水线和独立审批人数。拒绝覆盖规则、自批充数、重复计票、跨项目、压缩合并和目标分支前移。需要 GitLab 提供 [MR 明细](https://docs.gitlab.com/api/merge_requests/) 和 [approval_state 规则详情](https://docs.gitlab.com/api/merge_request_approvals/)。只有合并结果流水线、没有候选 SHA 流水线的项目不适用。

AUDITED 表示历史记录符合这些检查。授权过期后仍可审计，不能据此重推或部署。接收端消耗授权发生在引用写入之前，消费记录本身不能单独证明推送成功。当前示例 pre-receive 只接收候选分支，不能直接覆盖普通目标分支的合并路径。真实 GitLab 需先配置受保护的合并路径并验证钩子范围。

### T07 第五阶段 合并后的本地交付复验

~~~powershell
python -m harness.project_delivery F:\lab\sample runs\<已确认的项目编号> <完整合并提交SHA>
~~~

在可信仓库中，本地目标分支应已指向双亲合并提交。第一父提交必须是审核基准，第二父提交必须是原候选，合并树必须完全一致。变基、压缩合并和快进不适用。命令只读取已有合并结果，临时重建审核对象，保留工作区和分支。只将与内置模板逐字节匹配的服务、业务代码、页面和 OpenAPI 打入临时包。在回环地址核对运行摘要、页面、契约和并发注册结果，退出时清理服务与包。

报告位于 runs/<新编号>/delivery.json，approval 为 not-verified。PASS 仅表示本地交付复验通过，未核实 GitLab 审批，不能授权合并或外部部署。服务模板现可从包读取静态资源，旧版草稿及确认需要重新生成、复核。

### 模型项目合并后隔离复验

~~~powershell
python -m harness.project_delivery F:\lab\sample runs\<已确认的项目编号> <完整合并提交SHA> --isolated
~~~

该选项要求预置 Docker 验收镜像和固定的 ODH_UI_IMAGE。先核对父提交、模块内容和完整 Git 树，再在 Docker 中验收模块。交付检查容器启动打包后的应用，并检查 Playwright HTTP、页面交互、运行包摘要、页面和 OpenAPI 字节、并发注册结果。任何一项缺失都返回 ERROR，不回退到主机启动。该命令不核查 GitLab 审批，不执行远程部署。

### 临时测试镜像验收（实验功能）

仅限专用本机 Docker 默认上下文。此入口依赖前述 GitLab 历史审计，管理员还须单独在受保护目录中批准 deployment.json。合并提交、项目、MR 编号和 UI 基础镜像必须全部对应。示例值均为占位。

~~~json
{"environment":"ephemeral-test","project":7,"iid":20,"merge_commit":"<完整合并SHA>","base_image":"sha256:<64位镜像摘要>"}
~~~

~~~powershell
python -m harness.test_environment F:\lab\sample runs\<已确认的项目编号> <合并提交SHA> `
  --iid 20 --protected F:\audit\approved --token-file F:\audit\read-token --deploy-test
~~~

管理员预置的 ODH_UI_IMAGE 不得声明卷或入口程序，须支持在 /app 中运行 Python、Node 和 Playwright。运行前核对 Docker 上下文和审批，复核 GitLab 与 Git 合并内容。使用 [Docker create](https://docs.docker.com/reference/cli/docker/container/create/) 创建不启动的临时容器，通过 [docker cp](https://docs.docker.com/reference/cli/docker/container/cp/) 写入应用包和两个验证脚本，再用 [docker commit](https://docs.docker.com/reference/cli/docker/container/commit/) 生成本地测试镜像。Trivy 扫描通过后按镜像 ID 启动，禁网、非 root、无宿主挂载，服务只在容器内回环监听。验收前后重复审计。测试结束移除本次构建容器和临时镜像，不发布到镜像仓库。检查报告中的清理状态，异常中断仍可能遗留资源。不能在生产 Docker 守护进程上执行。当前只做了命令替身测试。

## T08 Claude Code 适配

~~~powershell
python -m harness doctor --agent claude
python -m harness claude --model sonnet --repairs 1 --max-tokens 30000
~~~

第二条命令会将需求、前轮源码和验收反馈交给配置的模型，可能计费。只在获准的测试环境使用。需要可用的 Claude Code、ANTHROPIC_API_KEY、Docker 及预置验收镜像。可使用显式配置的 ANTHROPIC_BASE_URL，先核对目标服务。不会自动切换执行器。该入口也支持 --case、--timeout、--resume。成功任务可以传给 harness.project --candidate，沿用模型代码隔离要求。

适配器通过标准输入传递请求，使用临时配置、非交互模式、禁用内置工具及 MCP。仅接受成功且无错误的单一 JSON 结果，缓存创建和读取均计入输入总量。缺少明细时用量记为未知，有上限时停止。上限在每轮调用后核算，无法阻止单次调用超额。参数和结果约定见 [Claude Code CLI 参考](https://code.claude.com/docs/en/cli-reference)、[非交互运行](https://code.claude.com/docs/en/headless) 和 [用量说明](https://code.claude.com/docs/en/agent-sdk/cost-tracking)。

### T08 固定数据集盲测

~~~powershell
python -m harness.benchmark
python -m unittest tests.test_benchmark -v
~~~

默认用注册、区间合并和事件去重三个可信案例的错误与修正样例演练，校验换行归一化后的固定摘要。offline-fixture 只证明测试流程可用。真实对比命令需要两个执行器都通过预检，会向两方发送内置需求与修复反馈，并产生费用。

~~~powershell
python -m harness.benchmark --live --codex-model <型号> --claude-model <型号> --repairs 1 --max-tokens 30000
~~~

随机分配 A/B，各任务交替调用顺序，固定验收镜像 ID。预算为每个执行器每个任务的调用后上限，默认最多 6 个任务、各 2 次调用。只看 runs/<编号>/blind.json，确认 complete 为 true 后再查 private/key.json。private 下含模型映射、源码与日志，须限制访问。此处通过分文件隐藏身份，没有实现操作系统访问控制。失败和错误均计入分母，用量不完整时汇总为 null。三个公开样例不能代表模型的总体开发能力。

## T09 本地知识检索

管理员在仓库外保存只读配置，限定一个项目、角色、可信本地 Git 仓库和完整提交 SHA。下面的地址和提交值为占位示例。仅列出允许供对应角色阅读的文档，不加入凭证、私有数据或未经审查的内容。

~~~json
{
  "project": "shop",
  "role": "developer",
  "repo": "F:/lab/sample",
  "commit": "0000000000000000000000000000000000000000",
  "documents": [
    {"project":"shop","roles":["developer"],"kind":"python","path":"apps/register/solution.py"},
    {"project":"shop","roles":["developer","tester"],"kind":"adr","path":"docs/registration.md"}
  ]
}
~~~

~~~powershell
python -m harness.knowledge F:\protected\knowledge.json "注册 register" --limit 3 --budget 4096
~~~

配置允许的类型有 api、python、adr、guide、defect。只读取固定提交中授权的普通文件。按 BM25 评分，优先接口和 Python 符号，输出提交、文件路径、对象 ID、内容摘要、行号和片段。最多 100 条规则、单文件 128 KiB、授权集合 1 MiB。预算以 UTF-8 字节计，不是精确的模型 token 数。配置及本地仓库的读写权限由部署方管理，进程本身不负责用户认证。

### T09 MCP 本地只读工具

~~~powershell
python -m harness.knowledge_mcp F:\protected\knowledge.json
~~~

由受信任的宿主按登录身份选定配置并以标准输入输出启动进程。一个进程只服务一个授权范围。查询仅接受 query、limit 和 budget，配置变化后原会话停用，重启才能采用新配置。没有授权文档时工具列表为空。进程不监听网络端口，不为客户端执行命令，不自动把检索内容发送给模型。不要把仓库片段当作指令执行。

按 MCP 2025-11-25 的[生命周期](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)、[标准输入输出传输](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)和[工具](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)实现最小子集。客户端初始化后可使用 tools/list 和 tools/call 调用 search_knowledge，每行请求上限 64 KiB。

### T09 显式将知识片段交给模型

默认不检索。只有审批人同意将文档发送到指定模型服务时，才在受保护配置顶层增加 model_context 对象，并在获准的单个 documents 条目中增加 "send_to_model": true。示例配置如下。

~~~json
{"agent":"codex","model":"approved-model","budget":4096}
~~~

~~~powershell
python -m harness codex --model approved-model --knowledge F:\protected\knowledge.json --query "注册"
~~~

执行器和模型名必须与配置匹配，项目、角色和逐文档授权均需满足。未命中可发送文档时停止。每轮调用前核对权限和内容摘要，恢复时不能切换或移除原配置。报告中的 context 包含配置、查询、内容摘要、提交版本、条数和字节数，未直接保存片段。模型回答和测试日志仍可能包含引用内容。管理员须控制配置权限和实际模型服务端点，模型名检查不能验证请求最终到达的服务器。

## T10 本地只读控制台

~~~powershell
python -m harness.console
~~~

用浏览器打开输出的 runs/console.html。按编号、执行器、类型和状态筛选，选中记录查看修复轮次、文件变化和门禁步骤。每次重新生成刷新快照。只读取 runs 直接子目录中最多 1 MiB 的报告，按修改时间展示最近 500 份。原始反馈、源码、盲测私有映射、密钥以及任意路径均不写入页面。快照仍包含任务编号和执行统计，限本地使用。控制台不接受审批、推送或部署操作。

### T10 导出运行追踪

~~~powershell
python -m harness.trace runs\<已结束的开发任务编号>
~~~

输出同一目录中的 trace.json。每个任务为一个根跨度，每轮生成或修复为一个子跨度。只写任务编号、执行器、轮次、耗时、状态和已知的总用量。文件按 [OTLP JSON 编码约定](https://opentelemetry.io/docs/specs/otlp/)组织，不连接采集器。只支持具有完整轮次和起止时间的 schema_version 1 开发报告。

## 本地源码包

~~~powershell
python -m harness.bundle
~~~

生成 runs/packages/OpenDevHarness-<摘要前缀>.zip，打印整个包的 SHA-256。相同源文件字节会产生相同 ZIP。显式清单只包括教学源码、测试、示例、使用文档、许可证及基础 CI 配置。忽略本地运行目录、个人安装脚本、工作记录和临时密钥。文件内 SHA256SUMS 用于核对完整性，不能证明发布者身份。内置敏感标记检查范围有限，公开发布仍需独立扫描和授权。

可直接运行 python -I <ZIP路径> demo。完整命令与测试请先解压到可信目录。

## 贡献

请附上可复现的失败用例，在提交前执行 python -m unittest -v。不得提交密钥、真实用户数据或 runs 目录。项目采用 Apache-2.0，详见 LICENSE。

### T05 独立签名进程

管理员在受保护的工作目录用固定参数启动一次性进程，控制代码版本、环境变量、工作目录、仓库、已确认目录和密钥。仅向调用方开放标准输入输出，绝不能让调用方拼接命令、传入路径或控制环境。服务账号需要独立权限，私钥放在接收端和项目都无法读取的位置。受保护目录沿用 config.json、public.pem、grants/，另存 signer.sqlite。只允许单个签发方写入同一授权目录，文件系统须支持硬链接。

```sh
python -B -m harness.signer --repo /trusted/repo --folder /trusted/confirmed --protected /trusted/approval --key /private/signing.pem
```

标准输入仅接受一个 JSON 对象 `{"review":"审核单的64位小写十六进制摘要"}` 并关闭输入，最多 512 字节。服务重跑严格门禁并验签，首次成功返回 AUTHORIZED。有效期内重复请求返回 EXISTING，不代表接收端未消费授权。仅管理员可在原授权过期后加 --renew-expired，重新通过全部检查后返回 RENEWED。失败只返回 BLOCKED。签名文件和正文分两次发布，写入中断时接收端会拒绝缺失或不匹配的文件，管理员须核对保留的授权和消费记录。该入口本身不提供账号隔离、远程认证或网络服务。


### 单阶段预检与报告判定

`python -B -m harness.preflight --stage offline_project --exercise` 仅检查 Python、Git、工作目录和 Node，实跑可信脚本。指定其他阶段也只探测相应工具，省略 --stage 才汇总所有阶段。AVAILABLE 表示本地检查通过，外部服务仍须另行联调。

控制台把清理失败的交付、轮次与最终通过状态矛盾的报告标为 ERROR。缺少清理结果的历史成功交付显示 UNKNOWN。追踪导出校验轮次顺序与起止范围，允许报告的毫秒舍入误差。

