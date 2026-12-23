// Copyright (c) 2026 Scott Ratchford. MIT license (see LICENSE).
//
// Shaping and raster check using macOS CoreText/CoreGraphics directly.
// Usage: swift coretext_raster.swift FONT.ttf OUT.png PIXEL_SIZE TEXT
// Prints one JSON object describing the shaped line; writes OUT.png.

import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

guard CommandLine.arguments.count == 5 else {
    fputs("usage: coretext_raster.swift FONT.ttf OUT.png PIXEL_SIZE TEXT\n", stderr)
    exit(2)
}
let fontURL = URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL
let outputURL = URL(fileURLWithPath: CommandLine.arguments[2])
guard let size = Double(CommandLine.arguments[3]), size > 0 else {
    fputs("invalid pixel size\n", stderr)
    exit(2)
}
let text = CommandLine.arguments[4]

guard let provider = CGDataProvider(url: fontURL), let graphicsFont = CGFont(provider) else {
    fputs("cannot load font\n", stderr)
    exit(1)
}
let font = CTFontCreateWithGraphicsFont(graphicsFont, CGFloat(size), nil, nil)
let ink = CGColor(red: 17.0 / 255.0, green: 24.0 / 255.0, blue: 39.0 / 255.0, alpha: 1.0)
let attributes: [NSAttributedString.Key: Any] = [
    NSAttributedString.Key(kCTFontAttributeName as String): font,
    NSAttributedString.Key(kCTForegroundColorFromContextAttributeName as String): true,
]
let attributed = NSAttributedString(string: text, attributes: attributes)
let line = CTLineCreateWithAttributedString(attributed)

var glyphs = [Int]()
var positions = [[Double]]()
var runs = [[String: Any]]()
for item in CTLineGetGlyphRuns(line) as NSArray {
    let run = item as! CTRun
    let count = CTRunGetGlyphCount(run)
    var runGlyphs = [CGGlyph](repeating: 0, count: count)
    var runPositions = [CGPoint](repeating: .zero, count: count)
    var runAdvances = [CGSize](repeating: .zero, count: count)
    CTRunGetGlyphs(run, CFRange(location: 0, length: 0), &runGlyphs)
    CTRunGetPositions(run, CFRange(location: 0, length: 0), &runPositions)
    CTRunGetAdvances(run, CFRange(location: 0, length: 0), &runAdvances)
    for index in 0..<count {
        glyphs.append(Int(runGlyphs[index]))
        positions.append([Double(runPositions[index].x), Double(runPositions[index].y)])
    }
    var attrs = [String: Any]()
    if let runAttributes = CTRunGetAttributes(run) as? [String: Any] {
        for (key, value) in runAttributes {
            let description = String(describing: value)
            if key.contains("Font") || key.contains("Size") || key.contains("Foreground") || key.contains("Color") {
                attrs[key] = description
            }
        }
    }
    runs.append([
        "glyphCount": count,
        "advances": runAdvances.map { [Double($0.width), Double($0.height)] },
        "attributes": attrs,
    ])
}

var ascent: CGFloat = 0
var descent: CGFloat = 0
var leading: CGFloat = 0
let width = CTLineGetTypographicBounds(line, &ascent, &descent, &leading)
let lineBounds = CTLineGetBoundsWithOptions(line, [.useGlyphPathBounds])
let margin = 24.0
let pixelWidth = Int(ceil(width)) + Int(margin * 2)
let pixelHeight = Int(ceil(ascent + descent + leading)) + Int(margin * 2)
let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!
guard let context = CGContext(
    data: nil,
    width: pixelWidth,
    height: pixelHeight,
    bitsPerComponent: 8,
    bytesPerRow: 0,
    space: colorSpace,
    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
) else {
    fputs("cannot create bitmap context\n", stderr)
    exit(1)
}
context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
context.fill(CGRect(x: 0, y: 0, width: pixelWidth, height: pixelHeight))
context.setFillColor(ink)
context.textMatrix = .identity
context.textPosition = CGPoint(x: margin, y: margin + descent + leading)
CTLineDraw(line, context)

guard let image = context.makeImage(),
      let destination = CGImageDestinationCreateWithURL(
          outputURL as CFURL, UTType.png.identifier as CFString, 1, nil
      ) else {
    fputs("cannot create PNG\n", stderr)
    exit(1)
}
CGImageDestinationAddImage(destination, image, nil)
guard CGImageDestinationFinalize(destination) else {
    fputs("cannot write PNG\n", stderr)
    exit(1)
}

let info: [String: Any] = [
    "font": CTFontCopyPostScriptName(font) as String,
    "fontAscent": Double(CTFontGetAscent(font)),
    "fontDescent": Double(CTFontGetDescent(font)),
    "fontLeading": Double(CTFontGetLeading(font)),
    "glyphs": glyphs,
    "positions": positions,
    "runs": runs,
    "text": text,
    "typographicWidth": Double(width),
    "ascent": Double(ascent),
    "descent": Double(descent),
    "leading": Double(leading),
    "bitmap": [pixelWidth, pixelHeight],
    "lineBounds": [Double(lineBounds.minX), Double(lineBounds.minY),
                   Double(lineBounds.width), Double(lineBounds.height)],
]
let json = try JSONSerialization.data(withJSONObject: info, options: [.sortedKeys])
print(String(data: json, encoding: .utf8)!)
