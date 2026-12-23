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
    let numbers = row.split(separator: " ").compactMap { UInt32($0) }
    let scalars = numbers.dropLast(68)
    let laneStart = Int(numbers[numbers.count - 4])
    let expectedLanes = numbers[(numbers.count - 68)..<(numbers.count - 4)].map { CGGlyph($0) }
    let index = Int(numbers[numbers.count - 3])
    let expected = CGGlyph(numbers[numbers.count - 2])
    let expectedCount = Int(numbers.last!)
    let text = String(String.UnicodeScalarView(scalars.map { UnicodeScalar($0)! }))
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
    if actual.count != expectedCount || actual[index] != expected ||
        Array(actual[laneStart..<(laneStart + 64)]) != expectedLanes {
        if failures < 5 { print("CoreText mismatch at case \(tested), count \(actual.count)") }
        failures += 1
    }
    tested += 1
}
print("CoreText cases=\(tested); mismatches=\(failures)")
if failures != 0 { exit(1) }
