// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
// Optional functional check for dynamic.py's in-memory font on macOS CoreText.
import Foundation
import CoreText
import CoreGraphics

guard CommandLine.arguments.count == 3,
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let graphicsFont = CGFont(provider) else {
    fatalError("expected font and sample paths")
}
let font = CTFontCreateWithGraphicsFont(graphicsFont, 12, nil, nil)
let data = try String(contentsOfFile: CommandLine.arguments[2], encoding: .utf8)
var tested = 0
var mismatches = 0
for row in data.split(separator: "\n") {
    let values = row.split(separator: " ").compactMap { UInt32($0) }
    precondition(values.count == 5)
    let text = String(UnicodeScalar(0xE000)!) +
        String(UnicodeScalar(values[0])!) + String(UnicodeScalar(values[1])!)
    let attr = NSAttributedString(string: text,
        attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font])
    let line = CTLineCreateWithAttributedString(attr)
    let runs = CTLineGetGlyphRuns(line) as NSArray
    var actual: [CGGlyph] = []
    for item in runs {
        let run = item as! CTRun
        let count = CTRunGetGlyphCount(run)
        var glyphs = [CGGlyph](repeating: 0, count: count)
        CTRunGetGlyphs(run, CFRange(location: 0, length: count), &glyphs)
        actual.append(contentsOf: glyphs)
    }
    let expected = values[2...4].map { CGGlyph($0) }
    if actual != expected {
        if mismatches < 5 { print("CoreText mismatch \(text.unicodeScalars.map { $0.value }): \(actual) != \(expected)") }
        mismatches += 1
    }
    tested += 1
}
print("CoreText independently shaped positions=\(tested); mismatches=\(mismatches)")
if mismatches != 0 { exit(1) }
