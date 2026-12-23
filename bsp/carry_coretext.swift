// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import Foundation
import CoreText
import CoreGraphics
guard CommandLine.arguments.count == 4,
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let cgfont = CGFont(provider),
      let count = Int(CommandLine.arguments[3]) else { fatalError("expected font, samples, glyph count") }
let font = CTFontCreateWithGraphicsFont(cgfont, 12, nil, nil)
let data = try String(contentsOfFile: CommandLine.arguments[2], encoding: .utf8)
var tested = 0
var failures = 0
for row in data.split(separator: "\n") {
    let nums = row.split(separator: " ").compactMap { UInt32($0) }
    precondition(nums.count == 2 * count)
    let text = String(String.UnicodeScalarView(nums.prefix(count).map { UnicodeScalar($0)! }))
    let expected = nums.suffix(count).map { CGGlyph($0) }
    let attr = NSAttributedString(string: text,
        attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font])
    let runs = CTLineGetGlyphRuns(CTLineCreateWithAttributedString(attr)) as NSArray
    var actual: [CGGlyph] = []
    for item in runs {
        let run = item as! CTRun
        var result = [CGGlyph](repeating: 0, count: CTRunGetGlyphCount(run))
        CTRunGetGlyphs(run, CFRange(location: 0, length: result.count), &result)
        actual.append(contentsOf: result)
    }
    if actual != expected {
        if failures < 5 { print("CoreText mismatch at case \(tested)") }
        failures += 1
    }
    tested += 1
}
print("CoreText carry cases=\(tested); mismatches=\(failures)")
if failures != 0 { exit(1) }
