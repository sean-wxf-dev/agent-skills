# 内存证据分析

[English](memory.md) | 简体中文

先找故障指令、访问地址、虚拟内存区域、线程和调用者。保留原始异常子类型、异常码和完整指针位。从栈顶追溯到首个相关调用者。普通崩溃报告通常缺少分配历史。

ARM64 和 arm64e 数据访问故障先看 `fault.operand`。当栈顶 PC 和寄存器 PC 一致时，脚本可解析 `instructionByteStream.atPC` 前四字节中带无符号立即数偏移的整数 [LDR](https://support.arm.com/documentation/ddi0602/2025-06/Base-Instructions/LDR--immediate---Load-register--immediate--) 与 [STR](https://support.arm.com/documentation/ddi0602/2025-03/Base-Instructions/STR--immediate---Store-register--immediate--)，包括字节和半字变体。例如 `ldr x2, [x0, #32]`，若 x0 为零且异常地址是 0x20，说明访问使用了空基址。x0 为什么为零仍需调查。其他编码、寄存器缺失或 PC 无法核对时，操作数保持未知。地址不吻合时检查指针标签、访问宽度和原始报告。

| 证据 | 解释和验证方法 |
| --- | --- |
| PC 与异常地址相同 | 疑似取指失败。检查调用者和 LR，排查回调、函数指针、Block 或损坏的返回地址。返回地址能唯一匹配镜像时查看 `saved_lr`。LR 可能已经过期，需核对返回地址之前的调用指令。 |
| PC 与异常地址不同 | 疑似数据访问失败。对照 FAR 和 ESR，检查失败指令使用的操作数。寄存器证据冲突时保留不确定性。 |
| 地址小于 4096 | 提示检查空基址加字段偏移，需验证操作数。Objective-C 向 nil 发送消息通常是安全的。 |
| 日志明确提示可能的 PAC 失败 | 保留箭头前后的地址。指针被覆盖也会呈现类似特征，仅凭高位异常无法确认指针认证失败。 |
| objc_msgSend、retain/release、Swift 引用管理函数 | 同时考虑过早释放、对象内存被覆盖、桥接错误和并发访问。Objective-C 用 Zombies 复现并追踪对象历史。Swift 检查 unowned、非安全指针和回调生命周期。 |
| malloc/free 或缓冲区操作 | 检查分配器消息、边界、长度、容量和所有权转移。非法写入可能早于检测到错误的 free。使用 AddressSanitizer 复现同一路径。 |
| 栈保护区且有重复栈帧 | 检查递归、回调重入及大块栈分配。单独的重复帧也可能由栈展开错误导致。 |
| 故障随调度改变 | 在支持的模拟器配置下单独运行 Thread Sanitizer，排查共享状态写入和取消时序，与 ASan 分开验证。 |

ARM64 方法入口处 x0 和 x1 可能分别保存 Objective-C 接收者与选择器。函数内部可能复用这些寄存器。确认具体对象前先对照故障指令的操作数。若有对应的可执行文件，先用 `xcrun dwarfdump --uuid` 核验 UUID 和架构，再结合源码或调试器查看镜像偏移处的指令。静态地址按文件的首选文本段地址加镜像偏移计算。不要跨进程复用运行时 PC。对于基址加偏移的指令，验证计算结果是否等于故障地址。地址吻合可以确认访问位置，分配历史仍需额外证据。

明确的僵尸对象诊断支持向已释放实例发送消息。ASan 的 heap-use-after-free 诊断支持该次运行发生了释放后访问。分别列出访问、释放、分配三段调用栈以及缺失部分。例如回调在清理后仍访问资源，应验证取消和完成的顺序。将复现与线上事件关联前要对照构建和调用路径。缺少历史时将释放后访问列为假设，明确需要什么证据才能确认。

[Apple 内存访问崩溃](https://developer.apple.com/documentation/xcode/investigating-memory-access-crashes) · [僵尸对象](https://developer.apple.com/documentation/xcode/investigating-crashes-for-zombie-objects) · [AddressSanitizer](https://clang.llvm.org/docs/AddressSanitizer.html)
