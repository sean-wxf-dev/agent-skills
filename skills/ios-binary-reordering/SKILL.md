---
name: ios-binary-reordering
description: Use when an iOS or macOS project needs a startup linker order file, binary reordering, SanitizerCoverage startup symbol collection, or repair of a stale .order file.
---

# iOS Binary Reordering

English | [简体中文](SKILL.zh-CN.md)

Generate a traceable startup order file for Objective-C, C/C++, Swift, or mixed projects. Discover all project paths, targets, schemes, configurations, architectures, and capture milestones from the current task.

## Choose the deliverable

| Available evidence | Deliverable |
| --- | --- |
| Fresh startup trace and UUID-matched unstripped image | Measured first-hit `.order` |
| Historical order and current image, without a fresh trace | Candidate preserving historical order, explicitly labeled |
| Source code or symbol table only | Capture integration and symbol inventory; runtime order remains unknown |

## Workflow

1. **Scope.** Inspect existing order files, build scripts, and settings. Find the Mach-O containing application code, possibly `.debug.dylib`. Record image, architecture, user state, and startup milestone. Preserve production `ORDER_FILE` settings when asked only to generate a file.
2. **Instrument.** Read [references/integration.md](references/integration.md). Copy the collector assets into a project-selected support directory and compile once in the capture target/configuration. Isolate capture behind an explicit switch. Use a small fixture with the selected compiler and optimization flags to verify `+load`, constructors, and Swift entry coverage. Configure Clang and Swift separately.
3. **Run.** Use available Xcode tooling or CLI, reuse the task's build directory, and save logs. After a successful build, install and restart the app. Observe the intended screen/milestone and retrieve its sandbox trace. If a tool times out, inspect the existing build process before starting another.
4. **Export.** Use the command below; see `--help`. Resolve UUID, architecture, loss count, or code-range failures before proceeding. Preserve raw trace, provenance, and first-hit order. Do not reverse the list, alphabetize symbols, or demangle linker names.
5. **Verify and deliver.** Check nonempty unique output, `+load`/`_main` ordering, helper exclusion, and SHA256. Report target/image coverage, uninstrumented dependencies, and simulator/device and Debug/Release boundaries. When enabling reordering is also requested, disable capture, set `ORDER_FILE` for the selected link step, and inspect Link Map and warnings. Performance claims require measured launch/Page Fault comparisons.

```sh
python3 "$SKILL_DIR/scripts/generate.py" \
  --binary "$CAPTURE_IMAGE" --trace "$TRACE_JSON" \
  --output "$OUTPUT_DIR/launch.order"
```

Resolve `SKILL_DIR` to this skill's directory; other variables come from the current task. `--seed` produces only a historical candidate. `--arch` supports `arm64`/`x86_64`; new traces record their architecture.

## Important boundaries

- Callbacks use constant-initialized C storage, avoiding early Objective-C, allocation, and logging. Guard states 0/1/2 preserve callbacks arriving before initialization. Caller-side zero-guard checks may still omit early calls: verify pre-main coverage with actual optimization flags.
- Static dependencies require instrumentation; dynamic images need separate capture/linking. Main-target flags do not instrument prebuilt SDKs.
- A timer defines a window, may run late, and is not an exact first-frame boundary. Lock acquisition approximates cross-thread first-hit order.
- Estimate disk and concurrency from the project. Preserve incremental work if resources run out. Limit cleanup to proven task-owned regenerable files, avoiding active compiler inputs and unrelated caches.

## Self-test

```sh
python3 -m unittest discover -s "$SKILL_DIR/scripts" -p 'test_*.py'
```

macOS tests compile, execute, and relink an isolated Mach-O without touching the application. Also validate coverage with the actual project's compiler, optimization, and startup state. Technical sources and integration details are in [references/integration.md](references/integration.md).
