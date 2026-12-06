// Compile exactly once as Objective-C with ARC in an opt-in capture build.
#import "LaunchOrderCollector.h"
#import <Foundation/Foundation.h>
#import <dlfcn.h>
#import <mach-o/dyld.h>
#import <mach-o/loader.h>
#import <stdatomic.h>
#import <stdint.h>
#import <math.h>

#define LO_NOCOV __attribute__((no_sanitize("coverage"), noinline))
#ifndef LO_CAPACITY
#define LO_CAPACITY 262144
#endif
static atomic_flag lo_lock = ATOMIC_FLAG_INIT;
static uintptr_t lo_pcs[LO_CAPACITY];
static size_t lo_count;
static size_t lo_dropped;
static bool lo_stopped;
static NSTimeInterval lo_delay = -1;
#if defined(__arm64e__)
#error arm64e requires explicit pointer-authentication and architecture support.
#elif defined(__arm64__)
#define LO_ARCH @"arm64"
#elif defined(__x86_64__)
#define LO_ARCH @"x86_64"
#else
#error This collector supports only 64-bit arm64 and x86_64 Mach-O images.
#endif
#ifndef LO_OUTPUT_FILENAME
#define LO_OUTPUT_FILENAME @"launch-order-trace.json"
#endif

LO_NOCOV void __sanitizer_cov_trace_pc_guard_init(uint32_t *start, uint32_t *stop) {
    // +load can execute before the sanitizer module constructor. Preserve
    // already-seen guards instead of rearming them after early callbacks.
    for (uint32_t *p = start; p < stop; ++p) {
        uint32_t expected = 0;
        __atomic_compare_exchange_n(p, &expected, 1, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED);
    }
}

LO_NOCOV void __sanitizer_cov_trace_pc_guard(uint32_t *guard) {
    if (__atomic_load_n(guard, __ATOMIC_RELAXED) == 2) return;
    uintptr_t pc = (uintptr_t)__builtin_return_address(0);
    while (atomic_flag_test_and_set_explicit(&lo_lock, memory_order_acquire)) {}
    if (!lo_stopped && __atomic_exchange_n(guard, 2, __ATOMIC_RELAXED) != 2) {
        if (lo_count < LO_CAPACITY) lo_pcs[lo_count++] = pc;
        else ++lo_dropped;
    }
    atomic_flag_clear_explicit(&lo_lock, memory_order_release);
}

LO_NOCOV void LOStopAndExport(void) {
    while (atomic_flag_test_and_set_explicit(&lo_lock, memory_order_acquire)) {}
    lo_stopped = true;
    atomic_flag_clear_explicit(&lo_lock, memory_order_release);
    // The collector may live in Xcode's debug dylib, rather than the app stub.
    Dl_info own;
    if (!dladdr((const void *)&LOStopAndExport, &own)) return;
    const struct mach_header_64 *header = own.dli_fbase;
    intptr_t slide = 0;
    for (uint32_t i=0; i<_dyld_image_count(); ++i) {
        if (_dyld_get_image_header(i) == (const void *)header) slide = _dyld_get_image_vmaddr_slide(i);
    }
    NSString *uuid = nil;
    const struct load_command *cmd = (const void *)(header + 1);
    for (uint32_t i=0; i<header->ncmds; ++i) {
        if (cmd->cmd == LC_UUID) {
            uuid = [[NSUUID alloc] initWithUUIDBytes:((const struct uuid_command *)cmd)->uuid].UUIDString;
            break;
        }
        cmd = (const void *)((const char *)cmd + cmd->cmdsize);
    }
    NSMutableArray *pcs = [NSMutableArray array];
    size_t excluded = 0;
    for (size_t i=0; i<lo_count; ++i) {
        Dl_info info;
        if (!dladdr((void *)lo_pcs[i], &info) || info.dli_fbase != own.dli_fbase) { ++excluded; continue; }
        [pcs addObject:[NSString stringWithFormat:@"0x%llx", (unsigned long long)(lo_pcs[i]-slide)]];
    }
    if (!uuid) { NSLog(@"LaunchOrder: missing image UUID"); return; }
    NSDictionary *trace = @{@"format":@1, @"uuid":uuid, @"pcs":pcs, @"architecture":LO_ARCH,
        @"image":@(own.dli_fname), @"dropped":@(lo_dropped),
        @"excluded_other_images":@(excluded), @"capture_window": (lo_delay < 0 ? @"pre-main through explicit stop" : [NSString stringWithFormat:@"pre-main through main-queue timer scheduled with %.3f seconds delay from LOScheduleExport call; execution may be delayed",lo_delay])};
    NSError *error = nil;
    NSData *data = [NSJSONSerialization dataWithJSONObject:trace options:NSJSONWritingPrettyPrinted error:&error];
    NSString *path = [NSTemporaryDirectory() stringByAppendingPathComponent:LO_OUTPUT_FILENAME];
    if (!data || ![data writeToFile:path options:NSDataWritingAtomic error:&error]) NSLog(@"LaunchOrder error: %@",error);
    else NSLog(@"LaunchOrder exported %lu PCs to %@",(unsigned long)pcs.count,path);
}

LO_NOCOV void LOScheduleExport(NSTimeInterval delay) {
    if (!isfinite(delay) || delay < 0) { NSLog(@"LaunchOrder: delay must be finite and nonnegative"); return; }
    lo_delay = delay;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(delay*NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        LOStopAndExport();
    });
}
