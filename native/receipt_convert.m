#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>
#import <ImageIO/ImageIO.h>

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 3) {
            fprintf(stderr, "Использование: receipt_convert <input-image> <output-png>\n");
            return 2;
        }

        NSURL *inputURL = [NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[1]]];
        NSURL *outputURL = [NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[2]]];

        CGImageSourceRef source = CGImageSourceCreateWithURL((__bridge CFURLRef)inputURL, NULL);
        if (source == NULL) {
            fprintf(stderr, "Не удалось открыть изображение: %s\n", argv[1]);
            return 1;
        }

        NSDictionary *options = @{
            (NSString *)kCGImageSourceCreateThumbnailFromImageAlways: @YES,
            (NSString *)kCGImageSourceCreateThumbnailWithTransform: @YES,
            (NSString *)kCGImageSourceThumbnailMaxPixelSize: @4000
        };
        CGImageRef sourceImage = CGImageSourceCreateThumbnailAtIndex(source, 0, (__bridge CFDictionaryRef)options);
        CFRelease(source);

        if (sourceImage == NULL) {
            fprintf(stderr, "Неподдерживаемый формат изображения: %s\n", argv[1]);
            return 1;
        }

        CGImageDestinationRef destination = CGImageDestinationCreateWithURL(
            (__bridge CFURLRef)outputURL,
            CFSTR("public.png"),
            1,
            NULL
        );

        if (destination == NULL) {
            CGImageRelease(sourceImage);
            fprintf(stderr, "Не удалось создать PNG: %s\n", argv[2]);
            return 1;
        }

        CGImageDestinationAddImage(destination, sourceImage, NULL);
        BOOL ok = CGImageDestinationFinalize(destination);
        CFRelease(destination);
        CGImageRelease(sourceImage);

        if (!ok) {
            fprintf(stderr, "Не удалось записать PNG: %s\n", argv[2]);
            return 1;
        }
    }
    return 0;
}
