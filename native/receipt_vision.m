#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>
#import <ImageIO/ImageIO.h>
#import <Vision/Vision.h>

static NSString *RoundedString(double value) {
    return [NSString stringWithFormat:@"%.2f", value];
}

static CGImagePropertyOrientation OrientationFromSource(CGImageSourceRef source) {
    NSDictionary *properties = CFBridgingRelease(CGImageSourceCopyPropertiesAtIndex(source, 0, NULL));
    NSNumber *orientation = properties[(NSString *)kCGImagePropertyOrientation];

    switch (orientation.intValue) {
        case 2: return kCGImagePropertyOrientationUpMirrored;
        case 3: return kCGImagePropertyOrientationDown;
        case 4: return kCGImagePropertyOrientationDownMirrored;
        case 5: return kCGImagePropertyOrientationLeftMirrored;
        case 6: return kCGImagePropertyOrientationRight;
        case 7: return kCGImagePropertyOrientationRightMirrored;
        case 8: return kCGImagePropertyOrientationLeft;
        default: return kCGImagePropertyOrientationUp;
    }
}

static NSDictionary *AnalyzeQuality(CGImageRef image) {
    const size_t originalWidth = CGImageGetWidth(image);
    const size_t originalHeight = CGImageGetHeight(image);
    const double scale = MIN(1.0, 320.0 / (double)originalWidth);
    const size_t width = MAX((size_t)64, (size_t)((double)originalWidth * scale));
    const size_t height = MAX((size_t)64, (size_t)((double)originalHeight * scale));
    const size_t pixelCount = width * height;
    uint8_t *pixels = calloc(pixelCount, sizeof(uint8_t));

    if (pixels == NULL) {
        return @{
            @"sharpnessScore": @0,
            @"overexposedPixelRatio": @0,
            @"underexposedPixelRatio": @0,
            @"warnings": @[@"Не удалось выделить память для анализа качества"]
        };
    }

    CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceGray();
    CGContextRef context = CGBitmapContextCreate(
        pixels,
        width,
        height,
        8,
        width,
        colorSpace,
        kCGImageAlphaNone
    );
    CGColorSpaceRelease(colorSpace);

    if (context == NULL) {
        free(pixels);
        return @{
            @"sharpnessScore": @0,
            @"overexposedPixelRatio": @0,
            @"underexposedPixelRatio": @0,
            @"warnings": @[@"Не удалось подготовить изображение для анализа качества"]
        };
    }

    CGContextSetInterpolationQuality(context, kCGInterpolationMedium);
    CGContextDrawImage(context, CGRectMake(0, 0, width, height), image);
    CGContextRelease(context);

    size_t overexposed = 0;
    size_t underexposed = 0;
    size_t darkInkPixels = 0;

    for (size_t index = 0; index < pixelCount; index++) {
        if (pixels[index] >= 245) {
            overexposed++;
        } else if (pixels[index] <= 25) {
            underexposed++;
        }

        if (pixels[index] <= 120) {
            darkInkPixels++;
        }
    }

    double mean = 0.0;
    double meanSquare = 0.0;
    size_t laplacianCount = 0;

    if (width > 2 && height > 2) {
        for (size_t y = 1; y < height - 1; y++) {
            for (size_t x = 1; x < width - 1; x++) {
                const double center = pixels[y * width + x];
                const double left = pixels[y * width + x - 1];
                const double right = pixels[y * width + x + 1];
                const double top = pixels[(y - 1) * width + x];
                const double bottom = pixels[(y + 1) * width + x];
                const double laplacian = (4.0 * center) - left - right - top - bottom;
                mean += laplacian;
                meanSquare += laplacian * laplacian;
                laplacianCount++;
            }
        }
    }

    free(pixels);

    if (laplacianCount == 0) {
        laplacianCount = 1;
    }

    mean = mean / (double)laplacianCount;
    const double sharpness = (meanSquare / (double)laplacianCount) - (mean * mean);
    const double overexposedRatio = (double)overexposed / (double)pixelCount;
    const double underexposedRatio = (double)underexposed / (double)pixelCount;
    const double darkInkRatio = (double)darkInkPixels / (double)pixelCount;
    NSMutableArray *warnings = [NSMutableArray array];

    if (MAX(originalWidth, originalHeight) < 1200 || MIN(originalWidth, originalHeight) < 650) {
        [warnings addObject:[NSString stringWithFormat:@"Низкое разрешение изображения: %zux%zu", originalWidth, originalHeight]];
    }
    if (sharpness < 90.0) {
        [warnings addObject:[NSString stringWithFormat:@"Возможное размытие: sharpness=%@", RoundedString(sharpness)]];
    }
    BOOL likelyReadableWhiteReceipt = sharpness >= 90.0 && darkInkRatio >= 0.003;
    if (overexposedRatio > 0.24 && !likelyReadableWhiteReceipt) {
        [warnings addObject:[NSString stringWithFormat:@"Возможные засветы: %@%% ярких пикселей", RoundedString(overexposedRatio * 100.0)]];
    }
    if (underexposedRatio > 0.28) {
        [warnings addObject:[NSString stringWithFormat:@"Изображение слишком темное: %@%% темных пикселей", RoundedString(underexposedRatio * 100.0)]];
    }

    return @{
        @"sharpnessScore": @(sharpness),
        @"overexposedPixelRatio": @(overexposedRatio),
        @"underexposedPixelRatio": @(underexposedRatio),
        @"warnings": warnings
    };
}

static CGImageRef CreateVisionCompatibleImage(CGImageRef sourceImage) {
    const size_t width = CGImageGetWidth(sourceImage);
    const size_t height = CGImageGetHeight(sourceImage);
    CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceRGB();
    CGContextRef context = CGBitmapContextCreate(
        NULL,
        width,
        height,
        8,
        width * 4,
        colorSpace,
        kCGImageAlphaNoneSkipLast | kCGBitmapByteOrder32Big
    );
    CGColorSpaceRelease(colorSpace);

    if (context == NULL) {
        return NULL;
    }

    CGContextSetRGBFillColor(context, 1.0, 1.0, 1.0, 1.0);
    CGContextFillRect(context, CGRectMake(0, 0, width, height));
    CGContextDrawImage(context, CGRectMake(0, 0, width, height), sourceImage);
    CGImageRef normalizedImage = CGBitmapContextCreateImage(context);
    CGContextRelease(context);
    return normalizedImage;
}

static NSArray *DetectBarcodes(CGImageRef image, CGImagePropertyOrientation orientation, NSError **error) {
    VNDetectBarcodesRequest *request = [[VNDetectBarcodesRequest alloc] init];
    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image orientation:orientation options:@{}];

    if (![handler performRequests:@[request] error:error]) {
        return @[];
    }

    NSMutableArray *barcodes = [NSMutableArray array];
    for (VNBarcodeObservation *observation in request.results) {
        NSString *payload = [observation.payloadStringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        if (payload.length == 0) {
            continue;
        }
        [barcodes addObject:@{
            @"symbology": observation.symbology ?: @"",
            @"payload": payload,
            @"confidence": @(observation.confidence)
        }];
    }
    return barcodes;
}

static NSArray *SupportedTextRecognitionLanguages(void) {
    NSError *error = nil;
    VNRecognizeTextRequest *request = [[VNRecognizeTextRequest alloc] init];
    request.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
    NSUInteger latestRevision = VNRecognizeTextRequest.supportedRevisions.lastIndex;
    if (latestRevision != NSNotFound) {
        request.revision = latestRevision;
    }

    NSArray *languages = [request supportedRecognitionLanguagesAndReturnError:&error];
    if (languages == nil || error != nil) {
        return @[];
    }
    return languages;
}

static NSArray *PreferredRecognitionLanguages(void) {
    NSArray *supported = SupportedTextRecognitionLanguages();
    NSArray *preferred = @[@"ru-RU", @"ru", @"en-US", @"en"];
    NSMutableArray *result = [NSMutableArray array];

    for (NSString *language in preferred) {
        if ([supported containsObject:language]) {
            [result addObject:language];
        }
    }

    return result;
}

static NSArray *RecognizeTextWithLevel(CGImageRef image, CGImagePropertyOrientation orientation, VNRequestTextRecognitionLevel level, NSError **error) {
    VNRecognizeTextRequest *request = [[VNRecognizeTextRequest alloc] init];
    request.recognitionLevel = level;
    NSUInteger latestRevision = VNRecognizeTextRequest.supportedRevisions.lastIndex;
    if (latestRevision != NSNotFound) {
        request.revision = latestRevision;
    }
    NSArray *languages = PreferredRecognitionLanguages();
    if (languages.count > 0) {
        request.recognitionLanguages = languages;
    }
    request.usesLanguageCorrection = YES;

    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image orientation:orientation options:@{}];
    if (![handler performRequests:@[request] error:error]) {
        return @[];
    }

    NSMutableArray *lines = [NSMutableArray array];
    for (VNRecognizedTextObservation *observation in request.results) {
        VNRecognizedText *candidate = [[observation topCandidates:1] firstObject];
        NSString *text = [candidate.string stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        if (text.length == 0) {
            continue;
        }

        CGRect box = observation.boundingBox;
        [lines addObject:@{
            @"text": text,
            @"confidence": @(candidate.confidence),
            @"boundingBox": @{
                @"x": @(box.origin.x),
                @"y": @(box.origin.y),
                @"width": @(box.size.width),
                @"height": @(box.size.height)
            }
        }];
    }
    return lines;
}

static NSArray *RecognizeText(CGImageRef image, CGImagePropertyOrientation orientation, NSError **error) {
    NSArray *lines = RecognizeTextWithLevel(image, orientation, VNRequestTextRecognitionLevelAccurate, error);
    if (lines.count > 0 || (error != nil && *error != nil)) {
        return lines;
    }

    NSError *fastError = nil;
    NSArray *fastLines = RecognizeTextWithLevel(image, orientation, VNRequestTextRecognitionLevelFast, &fastError);
    if (fastLines.count > 0) {
        return fastLines;
    }

    return lines;
}

static void PrintJSON(id object) {
    NSData *data = [NSJSONSerialization dataWithJSONObject:object options:0 error:nil];
    if (data == nil) {
        fprintf(stderr, "Не удалось сериализовать JSON\n");
        exit(1);
    }
    fwrite(data.bytes, 1, data.length, stdout);
    fputc('\n', stdout);
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 2) {
            fprintf(stderr, "Использование: receipt_vision <image-path>\n");
            return 2;
        }

        NSString *path = [NSString stringWithUTF8String:argv[1]];
        NSURL *url = [NSURL fileURLWithPath:path];
        CGImageSourceRef source = CGImageSourceCreateWithURL((__bridge CFURLRef)url, NULL);

        if (source == NULL) {
            fprintf(stderr, "Не удалось открыть изображение: %s\n", argv[1]);
            return 1;
        }

        CGImageRef image = CGImageSourceCreateImageAtIndex(source, 0, NULL);
        if (image == NULL) {
            CFRelease(source);
            fprintf(stderr, "Неподдерживаемый формат изображения: %s\n", argv[1]);
            return 1;
        }

        CGImagePropertyOrientation orientation = OrientationFromSource(source);
        CGImageRef visionImage = CreateVisionCompatibleImage(image);
        if (visionImage == NULL) {
            CGImageRelease(image);
            CFRelease(source);
            fprintf(stderr, "Не удалось нормализовать изображение для Vision: %s\n", argv[1]);
            return 1;
        }

        NSDictionary *quality = AnalyzeQuality(image);

        NSError *barcodeError = nil;
        NSArray *barcodes = DetectBarcodes(visionImage, orientation, &barcodeError);

        NSError *textError = nil;
        NSArray *lines = RecognizeText(visionImage, orientation, &textError);

        NSMutableArray *warnings = [NSMutableArray array];
        if (barcodeError != nil) {
            [warnings addObject:[NSString stringWithFormat:@"Ошибка barcode detection: %@", barcodeError.localizedDescription]];
        }

        if (textError != nil) {
            CGImageRelease(visionImage);
            CGImageRelease(image);
            CFRelease(source);
            fprintf(stderr, "Ошибка OCR: %s\n", textError.localizedDescription.UTF8String);
            return 1;
        }

        NSMutableDictionary *result = [@{
            @"width": @((int)CGImageGetWidth(image)),
            @"height": @((int)CGImageGetHeight(image)),
            @"quality": quality,
            @"barcodes": barcodes,
            @"lines": lines,
            @"supportedLanguages": SupportedTextRecognitionLanguages()
        } mutableCopy];

        if (warnings.count > 0) {
            result[@"warnings"] = warnings;
        }

        PrintJSON(result);

        CGImageRelease(visionImage);
        CGImageRelease(image);
        CFRelease(source);
    }
    return 0;
}
