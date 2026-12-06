#import <Foundation/Foundation.h>

// Call control APIs on the main thread after entering main. The raw callback
// buffer is active before main, including pre-initialization callbacks.
FOUNDATION_EXPORT void LOStopAndExport(void);
FOUNDATION_EXPORT void LOScheduleExport(NSTimeInterval delay);
