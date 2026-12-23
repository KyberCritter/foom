// CoreText shaper probe for a single font file and single text string.
// MIT License. Copyright (c) 2026 Scott Ratchford.
//
// Usage: swift coretext_shape.swift <font.ttf> <text>
// Output: one JSON object per CTLine run:
//   {"runs":[{"glyphs":[gid,...],"advances":[x,...],"string_indices":[...]}]}
//
// This exercises CoreText's layout/shaper directly (the engine behind Cocoa
// text views). It is not a test of any particular editor application.

import Foundation
import CoreText
import CoreGraphics

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

let args = CommandLine.arguments
guard args.count >= 3 else {
    fail("usage: coretext_shape <font.ttf> <text>")
}
let fontPath = args[1]
let text = args[2]
let url = URL(fileURLWithPath: fontPath)

// Register in-process so CoreText can resolve the font if it wants a descriptor.
var regError: Unmanaged<CFError>?
_ = CTFontManagerRegisterFontsForURL(url as CFURL, .process, &regError)

guard let provider = CGDataProvider(url: url as CFURL) else {
    fail("cannot create CGDataProvider for \(fontPath)")
}
guard let cgFont = CGFont(provider) else {
    fail("cannot create CGFont for \(fontPath)")
}
let ctFont = CTFontCreateWithGraphicsFont(cgFont, 100.0, nil, nil)

let attributes: [NSAttributedString.Key: Any] = [
    NSAttributedString.Key(kCTFontAttributeName as String): ctFont
]
let attrString = NSAttributedString(string: text, attributes: attributes)
let line = CTLineCreateWithAttributedString(attrString)
let runs = (CTLineGetGlyphRuns(line) as? [CTRun]) ?? []

var runObjects: [[String: Any]] = []
for run in runs {
    let count = CTRunGetGlyphCount(run)
    if count == 0 {
        runObjects.append(["glyphs": [Int](), "advances": [Double](), "string_indices": [Int]()])
        continue
    }
    var glyphs = [CGGlyph](repeating: 0, count: count)
    var advances = [CGSize](repeating: .zero, count: count)
    var indices = [CFIndex](repeating: 0, count: count)
    glyphs.withUnsafeMutableBufferPointer { buf in
        CTRunGetGlyphs(run, CFRange(location: 0, length: count), buf.baseAddress!)
    }
    advances.withUnsafeMutableBufferPointer { buf in
        CTRunGetAdvances(run, CFRange(location: 0, length: count), buf.baseAddress!)
    }
    indices.withUnsafeMutableBufferPointer { buf in
        CTRunGetStringIndices(run, CFRange(location: 0, length: count), buf.baseAddress!)
    }
    runObjects.append([
        "glyphs": glyphs.map { Int($0) },
        "advances": advances.map { Double($0.width) },
        "string_indices": indices.map { Int($0) }
    ])
}

let result: [String: Any] = ["runs": runObjects]
let json = try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
print(String(data: json, encoding: .utf8)!)
