// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
// Inspect glyph IDs and untransformed x positions, without opening a GUI.
import Foundation
import CoreText
import CoreGraphics

guard CommandLine.arguments.count >= 2,
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let cg = CGFont(provider) else { fatalError("font path") }
let font = CTFontCreateWithGraphicsFont(cg, 1000, nil, nil)
for text in CommandLine.arguments.dropFirst(2) {
    let attr = NSAttributedString(string: text, attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font])
    let line = CTLineCreateWithAttributedString(attr)
    var ids = [Int]()
    var xs = [Double]()
    for item in CTLineGetGlyphRuns(line) as NSArray {
        let run = item as! CTRun
        let count = CTRunGetGlyphCount(run)
        var glyphs = [CGGlyph](repeating: 0, count: count)
        var positions = [CGPoint](repeating: .zero, count: count)
        CTRunGetGlyphs(run, CFRange(location: 0, length: 0), &glyphs)
        CTRunGetPositions(run, CFRange(location: 0, length: 0), &positions)
        ids += glyphs.map { Int($0) }
        xs += positions.map { Double($0.x) }
    }
    let bytes = try! JSONSerialization.data(withJSONObject: ["ids": ids, "x": xs])
    print(String(data: bytes, encoding: .utf8)!)
}
