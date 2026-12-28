# OpenDevHarness 本地上手

[中文指南](../../README.zh-CN.md) · [English](../en/quickstart.md)

在可信源码目录使用 Python 3.11 或更高版本。只需标准库即可运行第一部分。在 Windows 可将 python 替换为 py -3。

## 跟踪一次修复

~~~powershell
python -m harness demo
python -m harness demo --repairs 0
python -m harness eval
python -m harness.console
~~~

第一次运行使用故意写错的样例，两个并发请求会重复开户。验收拦截后，演示改用内置修正版，第二轮应通过。第二条命令不允许修复，预期拦截并返回退出码 1。打开 runs/console.html 查看运行记录。把第一条命令输出的任务目录传给 python -m harness.trace，即可在该目录生成本地追踪文件。

## 复核需求和补丁

~~~powershell
python -m harness.prototype example/registration.md
python -m harness.project F:\lab\sample --prototype example/registration.md
~~~

第二条命令需要已有本地 Git 仓库和 main 分支，使用已提交的版本。阅读新目录中的 review.json、openapi.json 和项目预览 preview.json。确认背景、验收标准、目标分支、目录和变更范围。如果同意，可在原命令后加 --confirm 和草稿完整摘要。只有确认后才生成可应用补丁。修改输入后重新审核。

## 本地验收与交付

~~~powershell
python -m harness.browser --script-only
python -m harness.delivery
python -m harness.benchmark
python -m unittest -q
~~~

表单脚本测试需要 Node.js，使用模拟 DOM 和真实回环 HTTP。交付演练需要 Git，核对成果包摘要、健康状态和 SQLite 并发结果。内置三任务演练使用固定样例。全量测试包含 Git 和 OpenSSL 集成。详见[环境清单](dependencies.md)。

## 外部服务

使用 python -m harness doctor 和 python -m harness.live 检查依赖。预检不上传代码。实际模型调用、外部扫描和提交需要项目授权及服务配置。请先阅读 [README](../../README.zh-CN.md) 的隔离和凭证要求。不要把用户数据、密钥或运行目录放进公开仓库。
