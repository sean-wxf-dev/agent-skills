# 贡献指南

[English](CONTRIBUTING.md) | 简体中文

## 新增或修改 skill

1. 每个 skill 放在 `skills/<小写连字符名称>/`，frontmatter 的 `name` 与目录名一致。
2. `SKILL.md` 使用英文，并提供 `SKILL.zh-CN.md`。英文文件是标准 agent 入口。重要参考文档提供相邻的 `*.zh-CN.md` 翻译，双向链接。
3. 必需脚本和资源保留在 skill 内，不依赖固定 App 名、业务模块、本机主目录、设备 UUID、某个 agent 专用工具或相邻 skill。
4. 只在能提高复用性时增加脚本。编译和运行验证使用隔离 fixture，注明平台要求和跳过的检查。
5. 能力说明与证据一致，区分历史候选、实际运行产物、链接验证及性能测量。

## 验证修改

仓库工具需要 Python 3.10+：

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/validate.py --test
```

Linux 运行可移植检查，macOS 额外运行 Mach-O 集成测试。修改行为时，用另一个项目或隔离 fixture 验证。安装示例与双语文档应同步检查。

不要提交凭据、签名材料、私有项目标识、App 二进制、构建缓存或真实用户数据。fixture 必须可按本仓库 MIT 许可证分发，并保留外部参考来源。

提交 PR 时说明用户可见的变化、影响的 skill，以及实际执行的检查。若 API 或集成仅适用于部分 agent，应明确边界，不应宣称已在全部 agent 内验证。
