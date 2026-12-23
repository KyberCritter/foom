// Copyright (c) 2026 Scott Ratchford. MIT license.
import Foundation
import CoreText
import CoreGraphics

let url = URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL
guard let provider = CGDataProvider(url: url), let graphicsFont = CGFont(provider) else { fatalError("font") }
let font = CTFontCreateWithGraphicsFont(graphicsFont, 12, nil, nil)
for text in CommandLine.arguments.dropFirst(2) {
    let attributed = NSAttributedString(string: text, attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font])
    let line = CTLineCreateWithAttributedString(attributed)
    let runs = CTLineGetGlyphRuns(line) as NSArray
    var glyphs = [Int]()
    for item in runs {
        let run = item as! CTRun
        let count = CTRunGetGlyphCount(run)
        var buffer = [CGGlyph](repeating: 0, count: count)
        CTRunGetGlyphs(run, CFRange(location: 0, length: 0), &buffer)
        glyphs += buffer.map { Int($0) }
    }
    let bytes = try! JSONSerialization.data(withJSONObject: glyphs)
    print(String(data: bytes, encoding: .utf8)!)
}
