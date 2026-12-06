---
name: ios-binary-reordering
description: Use when an iOS or macOS project needs a startup linker order file, binary reordering, SanitizerCoverage startup symbol collection, or repair of a stale .order file (二进制重排、启动符号采集).
---

# iOS 二进制重排

[English](SKILL.md) | 简体中文

为当前工程生成可追溯的启动 order file。适用于 Objective-C、C/C++、Swift 和混编工程；所有项目路径、target、scheme、配置、架构及采集结束点均从当前任务确定。

## 选择产物

| 可用证据 | 可交付结果 |
|---|---|
| 本次实际启动 trace + UUID 匹配的未剥离镜像 | 实测首次调用顺序的 `.order` |
| 旧 order + 当前镜像，缺少新 trace | 保留旧顺序的 candidate，并明确标注来源 |
| 只有源码或符号表 | 采集接入及符号清单；不能推断实际启动顺序 |

## 工作流程

1. **确定范围。** 检查现有 order、构建脚本及编译设置，识别真正承载业务代码的 Mach-O（可能是 `.debug.dylib`）。记录目标镜像、架构、用户状态及启动结束点。仅生成文件时保留现有正式 `ORDER_FILE` 设置。
2. **准备采集。** 先读 [references/integration.zh-CN.md](references/integration.zh-CN.md)。将 `assets/LaunchOrderCollector.h`、`.m` 复制到当前项目自选支持目录，只在指定采集 target/configuration 编译一次；使用显式开关隔离采集版本。先用小型 fixture 验证当前编译器与优化设置能记录 `+load`、constructor、Swift 函数。C 与 Swift 的插桩分别配置。
3. **运行。** 使用当前环境可用的 Xcode 工具或 CLI，复用本次构建目录，保存完整日志。构建成功后安装并重新启动，观察 App 达到约定页面/结束点，再取回沙盒 trace。工具等待超时后先检查原构建进程；继续跟踪同一任务。
4. **导出。** 运行下方命令；`scripts/generate.py --help` 提供参数。UUID、架构、丢失计数、代码范围任一不满足时修复输入或重采。保留原始 trace、元数据和首次命中顺序；不反转、不按名称排序、不 demangle 链接符号。
5. **验证与交付。** 检查输出非空、去重、`+load`/`_main` 顺序、collector helper 排除及 SHA256。报告覆盖的 target/image，未插桩的依赖，以及模拟器/真机和 Debug/Release 边界。若还要求启用重排，关闭插桩后在指定链接步骤设置 `ORDER_FILE`，检查 Link Map/链接警告；性能改善需另做 Instruments 启动与 Page Fault 对比。

```sh
python3 "$SKILL_DIR/scripts/generate.py" \
  --binary "$CAPTURE_IMAGE" --trace "$TRACE_JSON" \
  --output "$OUTPUT_DIR/launch.order"
```

`SKILL_DIR` 是本 skill 的实际目录；其他变量由当前工程确定。`--seed` 模式只生成历史候选；`--arch` 可选 `arm64` / `x86_64`，新 trace 自带架构。

## 关键限制

- 回调使用常量初始化的 C 缓冲区，避开早期 Objective-C、分配及日志；0/1/2 guard 状态保留先于初始化的回调。编译器可能在调用点检查零 guard，须以实际优化参数验证 pre-main 覆盖，不能仅凭实现宣称完整。
- 静态依赖需要实际插桩才有内部调用覆盖；不同动态镜像分别采集和链接。预编译 SDK 不能由主 target flags 补齐。
- 固定延时是启动窗口，主队列繁忙会延后；它不是精确首帧边界。锁取得顺序是多线程首次调用的近似次序。
- 按工程历史占用估算空间与并行度，不套固定磁盘门槛。空间不足时保留增量并明确剩余工作；缓存清理限定在可确认属于本次任务的可再生文件，避开活动编译输入和用户其他缓存。

## 自检

```sh
python3 -m unittest discover -s "$SKILL_DIR/scripts" -p 'test_*.py'
```

macOS 集成测试实际编译、运行、重链接小型 Mach-O；不触碰当前项目。额外用当前项目的编译器、优化参数和预期启动状态验证覆盖。

技术来源及工具适用边界见 [references/integration.zh-CN.md](references/integration.zh-CN.md)。
