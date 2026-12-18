# Agent Skills

[English](README.md) | 简体中文

供编程 agent 使用的可复用 skills。初期以 iOS 和 Apple 平台开发为主，也收录其他工程工作流。每个 skill 自包含，并采用 [Agent Skills 格式](https://agentskills.io/specification)。

文档默认使用英文，同时提供对应中文版本；agent 的标准入口始终是 `SKILL.md`。

## Skills

| Skill | 用途 | 运行要求 |
| --- | --- | --- |
| [ios-binary-reordering](skills/ios-binary-reordering/SKILL.zh-CN.md) | 采集启动调用，生成经过 UUID 校验的 Mach-O linker order file，并区分实测顺序与历史候选。 | macOS、Xcode 命令行工具、Python 3.10+；实际采集需要 iOS/macOS 工程 |
| [ios-crash-analysis](skills/ios-crash-analysis/SKILL.zh-CN.md) | 解析 Apple 崩溃日志、MetricKit、Jetsam 和 ASan，检查野指针等内存故障证据，使用匹配的本地 dSYM 符号化。 | 基础解析需要 Python 3.10+，符号化需要 macOS 和 Xcode 工具 |
| [ios-hang-analysis](skills/ios-hang-analysis/SKILL.zh-CN.md) | 排查主线程卡顿、MetricKit 卡顿调用树和同步等待链。 | Python 3.10+，直接读取 .trace 需要 macOS 和 Xcode |
| [ios-render-performance](skills/ios-render-performance/SKILL.zh-CN.md) | 关联掉帧区间和采样栈，按动态预算分析帧间隔。 | Python 3.10+，直接读取 .trace 需要 macOS 和 Xcode |
| [ios-launch-performance](skills/ios-launch-performance/SKILL.zh-CN.md) | 对比启动阶段和 XCTest 指标，分析 MetricKit 直方图及启动区间。 | Python 3.10+，直接读取 .trace 和 .xcresult 需要 macOS 和 Xcode |

## 安装

### Skills CLI

可以使用第三方 [Skills CLI](https://github.com/vercel-labs/skills)，Node.js 版本需满足其当前要求。完整[安装要求与参数](https://github.com/vercel-labs/skills/blob/main/docs/commands.md)由上游维护。

先列出可安装的 skills：

```sh
npx skills add sean-wxf-dev/agent-skills --list
```

选择所需的 skill 和 agent。下面的示例可替换为目录中任意 skill 名称。

```sh
# Codex
npx skills add sean-wxf-dev/agent-skills --skill ios-crash-analysis -a codex -g
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a codex -g

# Claude Code
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a claude-code -g

# Cursor
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a cursor -g

# OpenCode
npx skills add sean-wxf-dev/agent-skills --skill ios-binary-reordering -a opencode -g
```

重复 `-a` 可选择多个 agent，例如 `-a codex -a claude-code`。省略 `-g` 则安装到当前项目。也可以交互式选择：

```sh
npx skills add sean-wxf-dev/agent-skills
```

CLI 负责处理各 agent 的安装目录。安装 skill 不会安装 Xcode、运行依赖或启动 App 构建。其他 agent 的支持范围以 [CLI 的支持列表](https://github.com/vercel-labs/skills#supported-agents)为准。

### 手动安装

克隆到自己选择的位置：

```sh
git clone https://github.com/sean-wxf-dev/agent-skills.git
cd agent-skills
```

复制**整个 skill 目录**，包括脚本、模板和参考文档。复制前检查是否有同名 skill，并保留本地修改。

对于使用 `~/.codex/skills` 的 Codex 安装：

```sh
mkdir -p "$HOME/.codex/skills"
cp -R skills/ios-binary-reordering "$HOME/.codex/skills/"
```

如果当前 Codex 配置使用 `$CODEX_HOME/skills` 或共享的 `~/.agents/skills`，改用对应目录。

Claude Code：

```sh
mkdir -p "$HOME/.claude/skills"
cp -R skills/ios-binary-reordering "$HOME/.claude/skills/"
```

项目级安装中，支持共享目录的 agent 使用 `.agents/skills/ios-binary-reordering`，Claude Code 使用 `.claude/skills/ios-binary-reordering`。其他 agent 按其官方文档选择目录，或使用上面的 CLI。若安装后未发现新 skill，请重新加载或重启 agent。

## 使用

### 性能分析

```text
使用 $ios-hang-analysis 排查 hang.trace 里的无响应，检查是否有锁等待的证据。
使用 $ios-render-performance 分析 scroll.trace 中列表复用时的掉帧。
使用 $ios-launch-performance 对比 after.xcresult 和 before.xcresult 的启动性能。
```

每个 Skill 均可独立处理离线数据。输入格式和示例见各自的说明。

### 崩溃分析

```text
使用 $ios-crash-analysis 结合 Release.xcarchive 分析 incident.ips。哪些证据支持释放后访问？如何验证？
```

归档为可选输入。在本仓库运行 `python3 skills/ios-crash-analysis/scripts/analyze.py incident.ips` 可获取本地 JSON 报告。

### 二进制重排

Codex：

```text
使用 $ios-binary-reordering，为当前项目采集启动调用并生成经过验证的 order file。
```

Claude Code：

```text
/ios-binary-reordering 为当前项目生成经过验证的启动 order file。
```

其他 agent 可以根据描述自动选择 skill，或通过请求使用 `ios-binary-reordering`。需要中文回复时直接提出即可；安装英文入口不限制对话语言。

skill 会先识别当前工程、target、构建配置、架构和采集结束点，不预设 App 名、bundle ID、设备 UUID、目录结构、依赖管理工具或 MCP 服务。模拟器 Debug 采集不能证明真机 Release 的性能表现。

## 目录结构

```text
skills/<skill-name>/
├── SKILL.md                 # 标准英文 agent 入口
├── SKILL.zh-CN.md           # 中文翻译
├── agents/                 # 可选的 agent UI 元数据
├── assets/                 # 可复制到产物中的模板
├── scripts/                # 自包含工具与测试
└── references/             # 英文文档及 *.zh-CN.md 中文翻译
```

每个 skill 独立工作，可以单独安装。agent 专用元数据是可选补充，核心说明与脚本使用通用格式。

## 验证与贡献

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/validate.py --test
```

验证内容包括 skill 元数据、双语文档及相对 Markdown 链接，随后执行各 skill 的隔离测试。macOS 还会运行真实 Mach-O 编译、运行和重链接集成测试；其他平台跳过该测试。GitHub Actions 在 Linux 和 macOS 上运行检查。

贡献及翻译约定见 [CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md)。采用 [MIT 许可证](LICENSE)。
