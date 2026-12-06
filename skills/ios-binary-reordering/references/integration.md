# Integration and coverage verification

English | [简体中文](integration.zh-CN.md)

## Discover the project

Identify the actual App target from the workspace/project and schemes. Use the existing project generator or make localized edits, preserving flags, configurations, and user changes. Command-line global `OTHER_CFLAGS` propagates into dependencies and extensions, potentially causing missing/duplicate callbacks or capturing the wrong image. Prefer target-scoped capture variables or a dedicated configuration.

Use available XcodeBuildMCP, device tools, or `xcodebuild`/`simctl`. No particular MCP, dependency manager, directory, bundle ID, device, or lifecycle architecture is required. Inspect effective build settings; successful build output and exit status are prerequisites for running the capture.

## Add the collector

Copy `assets/LaunchOrderCollector.h` and `.m` into a project-selected directory. Add `.m` to Compile Sources for the image being captured and enable ARC. Isolate the collector and control calls from normal builds using target membership, capture-only source exclusions, or a conditional macro. Check for existing sanitizer runtime/coverage callbacks before defining another implementation.

The header exposes two main-thread control APIs:

- `LOStopAndExport()`: invoke at an explicit startup milestone; writes `launch-order-trace.json` into the sandbox temporary directory.
- `LOScheduleExport(delay)`: schedule export after the requested number of seconds from this API call, for example `LOScheduleExport(15.0)`. Use only when a fixed startup window is acceptable. Main-queue execution may be delayed, as recorded in the trace description.

Objective-C/C++ entry points include the header; compile the collector itself as Objective-C `.m`. For pure Swift apps, expose the header through the existing bridging header or a Clang module, then call from the appropriate App entry/lifecycle. Do not repeatedly schedule export from a SwiftUI `body`. The buffer accepts callbacks before main; calling the control API does not start pre-main collection.

Customize `LO_CAPACITY` or `LO_OUTPUT_FILENAME` with compile macros when needed. Check `dropped` before increasing capacity. Capture once per new process: no reset API is provided. Deduplicate first by guard, then by resolved linker symbol. Export errors are logged; absent or invalid trace data is not a successful capture.

## Compiler flags

Clang reference flags:

```text
-fsanitize-coverage=func,trace-pc-guard
```

Swift reference flags; first probe the installed compiler and selected SDK:

```text
-sanitize=undefined -sanitize-coverage=func,trace-pc-guard
```

Swift may require a sanitizer alongside coverage. Verify the emitted object references guard callbacks with `nm` before applying flags to a large target. Do not automatically enable high-overhead ASan just to satisfy coverage. Check whether C++ flags inherit C flags.

Collector functions use `no_sanitize("coverage")`; a per-file coverage exclusion is another option. Callbacks must avoid Objective-C initialization, asynchronous queues, and allocation. Guard states are 0=uninitialized, 1=initialized, 2=seen; init only CASes 0→1 to retain early hits. A compiler-generated caller-side `if (*guard)` can bypass callbacks before initialization; this scheme cannot recover those calls. Compile `scripts/collector_fixture.m` with actual optimization flags and verify `+load` precedes `_main`. If it fails, adapt the capture mechanism/flags or report the pre-main gap. A constructor-only test does not verify `+load`.

Under disk pressure, temporary `-g0` on the capture target can omit source DWARF while retaining linker symbols. Inspect final flag order and confirm the unstripped image still has function names. Preserve regular Debug settings. Clean caches after stopping builds, or restrict cleanup to task-owned outputs proven unused by the active build; cache pruning is not a required capture step.

## Images and trace data

Xcode Debug builds can put application implementations in `App.debug.dylib` while `App` is a launcher stub. The collector identifies its own image using a function address and records UUID, architecture, and unslid PCs; it excludes and counts events from other images. Resolve against the unstripped image with that UUID, not a rebuilt same-named image or launcher stub.

Static dependencies must also be compiled with instrumentation to include their internal calls. Capture dynamic dependencies separately. Report the coverage boundary when only the main target is instrumented.

## Export and link

`scripts/generate.py` checks the selected architecture with `dwarfdump --uuid`, `otool -l`, and `nm -nm`. Trace format must be 1 with integer `dropped` equal to zero. Legacy traces lacking architecture default to arm64, overridable with `--arch`; explicit trace architecture must match the selected architecture.

- Look up return PC−1 within `__TEXT,__text`; reject out-of-range PCs.
- Preserve spaces in Objective-C names and the raw C/C++/Swift linker name and underscores. Remove `nm`'s `(was a private external)` annotation.
- Exclude `___LOScheduleExport_block_invoke*`; custom collectors can exclude their own unique helpers with `--exclude-prefix`.
- Write `.order` and adjacent `.order.json` containing provenance, UUID, architecture, count, and SHA256. `--seed` retains existing historical symbols in their original order and labels output as a candidate.

The parser supports unstripped nlist symbols in `__TEXT,__text` for 64-bit arm64/x86_64. It does not cover custom code sections, armv7, or arm64e. Sparse/partially stripped symbols, non-function labels, and same-address aliases can make nearest-symbol attribution imprecise. Cross-check suspicious entries using code-atom intervals from the matching Link Map or Mach-O function-starts data; UUID equality alone does not prove complete function boundaries.

File generation does not enable linker reordering or establish a speedup. To enable it, disable capture flags, configure `ORDER_FILE`, then inspect symbol order, discarded symbols, and unmatched warnings in the actual image's link step. Revalidate after Release/LTO, user-state, or SDK changes. Evaluate production effects using device cold launches, App Launch/System Trace, or field metrics.

## Sources

- [Clang SanitizerCoverage](https://clang.llvm.org/docs/SanitizerCoverage.html): callback contracts, initialization, and caller-side guard conditions.
- [Apple: Reducing your app's launch time](https://developer.apple.com/documentation/xcode/reducing-your-app-s-launch-time): launch performance analysis.
- [Binary reordering article (Chinese)](https://github.com/ChaselAn/awesome-ios-interview/blob/main/articles/ios-advanced/启动优化/启动优化-二进制重排.md): background reading. Its sample is not the source of this tool; this skill preserves first-hit order and verifies early `+load` coverage.
