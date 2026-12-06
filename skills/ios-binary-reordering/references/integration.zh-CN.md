# 集成与覆盖验证

[English](integration.md) | 简体中文

## 发现当前工程

从 workspace/project 和 scheme 清单确定实际 App target；沿用已有项目生成工具或局部修改，保留原 flags、配置和用户改动。命令行全局 `OTHER_CFLAGS` 会传播到依赖与扩展，可能造成缺少回调、重复回调定义或采错镜像，优先 target 范围的采集变量或专用配置。

使用当前环境已有的 XcodeBuildMCP、设备工具或 `xcodebuild`/`simctl`；本 skill 不依赖某个 MCP、Pods、业务目录、bundle ID、设备型号或特定生命周期架构。构建前读取实际设置；日志中的构建成功与退出码是运行前提。

## 采集器接入

将 `assets/LaunchOrderCollector.h` 和 `.m` 放进工程自选目录；把 `.m` 加到被采集镜像的 Compile Sources，启用 ARC。默认构建应通过 target membership、专用配置的源文件排除或条件宏隔离采集器及启动调用，避免发布残留。若已有 sanitizer runtime/coverage 回调，先查重，不能再定义一套同名回调。

头文件公开两个控制 API：

- `LOStopAndExport()`：在明确的启动结束点从主线程调用，写沙盒临时目录 `launch-order-trace.json`。
- `LOScheduleExport(delay)`：在进入 main 后从主线程安排延时导出；delay 以秒为单位。仅在任务接受固定启动窗口时使用，例如 `LOScheduleExport(15.0)`。主队列任务可能延迟执行，trace 元数据会说明这一点。

Objective-C / C++ 入口通过头文件调用（采集器仍按 Objective-C `.m` 编译）。纯 Swift 工程将头文件接入现有 bridging header 或独立 Clang module，再从适当的 App 入口/生命周期调用。不要在 SwiftUI `body` 中重复安排导出。启动前缓冲已开启，调用控制 API 的时机不决定 pre-main 回调是否可被接收。

可通过编译宏调整 `LO_CAPACITY`、`LO_OUTPUT_FILENAME`；扩容前先看 `dropped`。每个新进程采集一次，无重启/重置 API。首次命中按 guard 去重，最终按链接符号再去重。导出失败会记录错误；未生成有效 trace 时不能宣称已采集。

## 编译参数

Clang 参考：

```text
-fsanitize-coverage=func,trace-pc-guard
```

Swift 参考（先用本机 compiler + 当前 SDK 验证）：

```text
-sanitize=undefined -sanitize-coverage=func,trace-pc-guard
```

Swift 对 coverage 参数可能要求 sanitizer。不能因为某组 flags 在另一个版本可用就直接套到全工程；小型 Swift 函数编译后用 `nm` 确认 guard 回调引用。不要为满足 coverage 条件自动切换为高开销的 ASan。C++ flags 检查是否继承 C flags。

采集器函数有 `no_sanitize("coverage")`；也可在单文件 flags 中取消 coverage。回调不能触发 ObjC 初始化、异步队列或堆分配。guard 0=尚未初始化、1=已初始化、2=已命中；init 只 CAS 0→1，保留早期命中。若工具链在调用点生成 `if (*guard)`，尚为零的 guard 会绕过回调，0/1/2 方案无法恢复这些事件。使用实际优化设置编译 `scripts/collector_fixture.m`，确认 `+load` 确实早于 `_main` 被记录；失败时调整采集机制/参数或明确 pre-main 缺口。不要用“constructor 测试通过”替代 `+load` 验证。

空间受限时，可对采集 target 临时使用 `-g0`，但先验证最终 flags 顺序，确认未剥离镜像仍含函数符号；源码 DWARF 与链接符号是两回事。保留正常 Debug 配置。对缓存的清理应在构建停止后进行，或仅清理能证明已经不再被当前构建使用的任务自有输出；无须将清缓存设为采集流程的固定步骤。

## 镜像和 trace

现代 Xcode Debug 构建可能将业务代码放到 `App.debug.dylib`，而 `App` 是启动壳。采集器用自身函数地址识别所在镜像，记录 UUID、架构和去 ASLR 的 PC，丢弃其他镜像的事件并计数。选择该 UUID 对应的未剥离镜像解析，不能拿重编后的同名文件或壳二进制代替。

为包含依赖内部调用，静态依赖需要单独编译插桩、在目标镜像中解析；动态依赖应独立采集。只插桩主 App 的结果必须报告覆盖边界。

## 导出与链接

`scripts/generate.py` 用所选架构的 `dwarfdump --uuid`、`otool -l` 和 `nm -nm` 校验镜像。新 trace 格式必须是 1，`dropped` 为 0。旧版无 architecture 的 trace 仅兼容默认 arm64，可显式指定 `--arch`；带 architecture 时禁止覆盖成其他架构。

- 以 return PC−1 查找 `__TEXT,__text` 中前一个符号，拒绝越界 PC。
- 保留 ObjC 方法名中的空格，以及 C / C++ / Swift 的原始链接名和下划线；去除 nm 的 `(was a private external)` 描述。
- 排除 `___LOScheduleExport_block_invoke*`；定制采集器可用 `--exclude-prefix` 排除其独有 helper。
- 输出 `.order` 与相邻 `.order.json`，包含来源、UUID、架构、符号数、SHA256。`--seed` 只保留仍存在的旧符号及原顺序，元数据明确标成 candidate。

解析器当前仅支持 64-bit arm64/x86_64、`__TEXT,__text` 和未剥离 nlist 符号；未覆盖自定义代码 section、armv7 或 arm64e。稀疏/剥离符号、内部非函数标签、同址别名可能导致 nearest-symbol 归属不精确；遇到可疑条目用对应 Link Map 的代码 atom 区间或 Mach-O function-starts 表核对，不要把 UUID 匹配当成完整函数边界证明。

生成文件不等于已启用链接重排，也不等于性能提升。启用时关闭采集 flags，将 `ORDER_FILE` 指向该文件，并在实际 App 镜像的 Link Map 中检查顺序、丢弃符号和 unmatched 警告。Release/LTO、用户状态或 SDK 版本改变后需重新验证；生产收益以真机冷启动、App Launch/System Trace 或线上指标衡量。

## 来源

- [Clang SanitizerCoverage](https://clang.llvm.org/docs/SanitizerCoverage.html)：回调契约、guard 初始化及调用点条件检查。
- [Apple: Reducing your app’s launch time](https://developer.apple.com/documentation/xcode/reducing-your-app-s-launch-time)：启动性能分析入口。
- [启动优化—二进制重排](https://github.com/ChaselAn/awesome-ios-interview/blob/main/articles/ios-advanced/启动优化/启动优化-二进制重排.md)：方法背景。该文示例不是本工具源码；本 skill 保留首次命中顺序，并验证早期 `+load`。
