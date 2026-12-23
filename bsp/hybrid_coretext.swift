// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import Foundation
import CoreText
import CoreGraphics
guard CommandLine.arguments.count == 3,
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let cgfont = CGFont(provider) else { fatalError("expected font and sample paths") }
let font = CTFontCreateWithGraphicsFont(cgfont, 12, nil, nil)
let data = try String(contentsOfFile: CommandLine.arguments[2], encoding: .utf8)
var tested = 0
var failures = 0
for row in data.split(separator: "\n") {
    let nums = row.split(separator: " ").compactMap { UInt32($0) }
    let text = String(String.UnicodeScalarView(nums.dropLast(10).map { UnicodeScalar($0)! }))
    let expected = nums[(nums.count - 10)..<(nums.count - 1)].map { CGGlyph($0) }
    let count = Int(nums.last!)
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
    if actual.count != count || Array(actual.prefix(9)) != expected {
        if failures < 5 { print("CoreText mismatch at case \(tested)") }
        failures += 1
    }
    tested += 1
}
print("CoreText hybrid cases=\(tested); mismatches=\(failures)")
if failures != 0 { exit(1) }
