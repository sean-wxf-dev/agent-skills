#include <unistd.h>
#define LO_OUTPUT_FILENAME [NSString stringWithFormat:@"launch-order-fixture-%d.json", getpid()]
#import "../assets/LaunchOrderCollector.m"

@interface LOTestLoad : NSObject
@end
@implementation LOTestLoad
+ (void)load { __asm__ volatile(""); }
@end

__attribute__((noinline)) void LOTestEarly(void) { __asm__ volatile(""); }
__attribute__((noinline)) void LOTestSecond(void) { __asm__ volatile(""); }
__attribute__((noinline)) void LOTestAfterStop(void) { __asm__ volatile(""); }
__attribute__((constructor)) static void LOTestBeforeMain(void) { LOTestEarly(); }
int main(void) {
    @autoreleasepool {
        if (getenv("LO_TEST_SCHEDULE")) {
            LOScheduleExport(0.0);
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 100*NSEC_PER_MSEC), dispatch_get_main_queue(), ^{ exit(0); });
            dispatch_main();
        }
        LOTestEarly();
        LOTestSecond();
        dispatch_apply(128, dispatch_get_global_queue(QOS_CLASS_DEFAULT,0), ^(size_t i) {
            LOTestEarly(); LOTestSecond();
        });
        LOStopAndExport();
        LOTestAfterStop();
        LOStopAndExport();
    }
}
