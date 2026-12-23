// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import Foundation
import CoreText
import CoreGraphics

guard CommandLine.arguments.count == 3,
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let graphicsFont = CGFont(provider) else { fatalError("expected font and sample paths") }
let font = CTFontCreateWithGraphicsFont(graphicsFont, 12, nil, nil)
let data = try String(contentsOfFile: CommandLine.arguments[2], encoding: .utf8)
var tested = 0
var mismatches = 0
for row in data.split(separator: "\n") {
    let values = row.split(separator: " ").compactMap { UInt32($0) }
    precondition(values.count == 18)
    let text = String(String.UnicodeScalarView(values[0..<9].map { UnicodeScalar($0)! }))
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
    let expected = values[9..<18].map { CGGlyph($0) }
    if actual != expected {
        if mismatches < 5 { print("CoreText mismatch: \(actual) != \(expected)") }
        mismatches += 1
    }
    tested += 1
}
print("CoreText independent cases=\(tested); mismatches=\(mismatches)")
if mismatches != 0 { exit(1) }
