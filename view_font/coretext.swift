// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import Foundation
import CoreText
import CoreGraphics

guard CommandLine.arguments.count == 3,
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let graphicsFont = CGFont(provider) else { fatalError("expected font and cases paths") }
let font = CTFontCreateWithGraphicsFont(graphicsFont, 32, nil, nil)
let data = try String(contentsOfFile: CommandLine.arguments[2], encoding: .utf8)
var tested = 0, mismatches = 0
for row in data.split(separator: "\n") {
    let v = row.split(separator: " ").compactMap { UInt32($0) }
    precondition(v.count == 128)
    let text = String(String.UnicodeScalarView(v[0..<96].map { UnicodeScalar($0)! }))
    let attr = NSAttributedString(string: text, attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font])
    let line = CTLineCreateWithAttributedString(attr)
    var actual: [CGGlyph] = []
    for item in CTLineGetGlyphRuns(line) as NSArray {
        let run = item as! CTRun
        var glyphs = [CGGlyph](repeating: 0, count: CTRunGetGlyphCount(run))
        CTRunGetGlyphs(run, CFRange(location: 0, length: 0), &glyphs)
        actual.append(contentsOf: glyphs)
    }
    if actual != v[96..<128].map({ CGGlyph($0) }) {
        if mismatches < 3 { print("mismatch state \(tested): \(actual)") }
        mismatches += 1
    }
    tested += 1
}
print("CoreText states=\(tested) columns=\(tested * 32) mismatches=\(mismatches)")
if mismatches != 0 { exit(1) }
