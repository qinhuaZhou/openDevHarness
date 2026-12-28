# 审核与测试交付

[文档首页](../README.md) · [English](../en/deployment.md) · [中文完整指南](../../README.zh-CN.md)

离线演练用 `python -m harness.rehearsal`。以下流程适用于已获授权的独立测试项目，详细命令和配置见中文完整指南 T05 至 T07。

1. 用 harness.project 预览变更，核对需求、基准提交、路径、契约和补丁。人工确认完整摘要后导出。输入变化后重新审核。
2. 用 harness.project_gate 检查完整树和模块，harness.project_mr 默认只做预览。LOCAL_PASS 仅供本地审查。
3. 独立审批人复核配置，签名端执行 Docker 验收、全项目扫描与真实浏览器测试。服务端 pre-receive 核对授权并防止重放。仅在专用候选接收端启用示例钩子。
4. 发布端用 --check-grant 核对授权。获准执行 --submit 后才会推送并创建合并请求。超时先核对远端提交和已有请求。
5. 合并后用 harness.project_audit 复核授权消费记录、流水线、审批和合并树。harness.project_delivery 验证制品及注册行为。模型实现必须加 --isolated。
6. 临时镜像测试另需 deployment.json 和专用 Docker 环境。核对镜像 ID、验收结果和清理状态，禁止在生产守护进程上执行。
