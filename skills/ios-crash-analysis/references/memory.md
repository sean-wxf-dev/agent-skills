# Memory evidence

English | [简体中文](memory.zh-CN.md)

Start with the faulting instruction, accessed address, VM region, thread and caller. Preserve the original exception subtype, codes and pointer bits. Read the stack from the innermost frame toward the first relevant caller. A crash report generally lacks allocation history.

For ARM64/arm64e data faults, inspect `fault.operand`. When the top PC agrees with the saved PC, the helper can decode the first four bytes of `instructionByteStream.atPC` for integer [LDR](https://support.arm.com/documentation/ddi0602/2025-06/Base-Instructions/LDR--immediate---Load-register--immediate--) and [STR](https://support.arm.com/documentation/ddi0602/2025-03/Base-Instructions/STR--immediate---Store-register--immediate--) with an unsigned immediate, including byte and halfword variants. For example, `ldr x2, [x0, #32]` with x0 zero and a fault at 0x20 supports a zero base. The reason x0 became zero remains open. Other encodings, missing registers or unverified PCs leave the operand unknown. A mismatch calls for inspecting pointer tags, the access width, and the raw report.

| Evidence | Interpretation and discriminating check |
| --- | --- |
| PC equals exception address | Suspect an invalid instruction fetch. Inspect the caller and LR for a callback, function pointer, block or corrupted return. `saved_lr` maps a return address to a unique image when possible. LR can be stale. Verify the preceding call before attributing it. |
| PC differs from exception address | Suspect a data access. Compare FAR and ESR. Check which operand the failing instruction used. Treat conflicting registers as uncertainty. |
| Address below 4096 | Heuristic for a null base plus field offset. Verify the operand. Messaging nil normally succeeds in Objective-C. |
| Explicit possible PAC failure | Preserve both displayed addresses. An overwritten pointer can mimic authentication failure. High bits alone do not prove PAC failure. |
| objc_msgSend, retain/release, Swift ownership runtime | Consider premature deallocation, overwritten object storage, unsafe bridging and unsynchronized ownership. For Objective-C, reproduce with Zombies and trace object history. For Swift inspect unowned references, unsafe pointers and callback lifetimes. |
| malloc/free or buffer routine | Check allocator messages, bounds, lengths, capacity and ownership transfer. The invalid write may precede the detecting free by many calls. Use AddressSanitizer on a matching scenario. |
| Stack guard with repeated frames | Inspect recursion, reentrant callbacks and large stack allocations. Repeated frames alone may come from unwinding errors. |
| Access varies with scheduling | Check shared mutation and cancellation under Thread Sanitizer in a supported Simulator configuration, separately from ASan. |

For ARM64, x0 and x1 may initially carry an Objective-C receiver and selector. A register snapshot inside a routine can reflect subsequent reuse. Match operands against the actual instruction before naming an object. For a matching executable, verify UUID and slice with `xcrun dwarfdump --uuid`, then inspect the local source or debugger disassembly at the image-relative location. Use the executable's preferred text address plus the image offset. Do not transplant a runtime PC between launches. If an instruction uses a base plus displacement, check that the calculated address equals the fault address. A matching address establishes the access, not the allocation history.

An explicit zombie diagnostic supports a message to a deallocated instance. An ASan heap-use-after-free diagnosis supports a freed allocation in that run. Report access, free and allocation traces separately, including missing traces. For example, a callback reading after teardown warrants testing cancellation and completion ordering. Check that the same build and path reproduce the production failure before linking incidents. Without history, label use-after-free as a hypothesis and specify the observation that would confirm it.

[Apple memory access crashes](https://developer.apple.com/documentation/xcode/investigating-memory-access-crashes) · [Zombie objects](https://developer.apple.com/documentation/xcode/investigating-crashes-for-zombie-objects) · [AddressSanitizer](https://clang.llvm.org/docs/AddressSanitizer.html)
