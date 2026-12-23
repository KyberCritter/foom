// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
// Batch CoreText shaper harness. Reads one JSON array of strings from stdin
// (or a file path as argv[2]) so long sequences avoid argv length limits,
// and reports glyph IDs, x positions, and per-string shaping latency (ms).
import Foundation
import CoreText
import CoreGraphics

guard CommandLine.arguments.count >= 2,
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let cg = CGFont(provider) else {
    fputs("usage: coretext <font.ttf> [input.json]\n", stderr)
    exit(1)
}
let font = CTFontCreateWithGraphicsFont(cg, 1000, nil, nil)
let data: Data
if CommandLine.arguments.count >= 3 {
    data = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[2]))
} else {
    data = FileHandle.standardInput.readDataToEndOfFile()
}
let inputs = try JSONSerialization.jsonObject(with: data) as! [String]
let attrKey = NSAttributedString.Key(kCTFontAttributeName as String)

func shape(_ text: String, includePositions: Bool) -> ([Int], [Double], Double) {
    let attributed = NSAttributedString(string: text, attributes: [attrKey: font])
    let start = DispatchTime.now().uptimeNanoseconds
    let line = CTLineCreateWithAttributedString(attributed)
    let elapsed = Double(DispatchTime.now().uptimeNanoseconds - start) / 1_000_000.0
    var ids = [Int]()
    var xs = [Double]()
    let runs = CTLineGetGlyphRuns(line) as NSArray
    for item in runs {
        let run = item as! CTRun
        let count = CTRunGetGlyphCount(run)
        var glyphs = [CGGlyph](repeating: 0, count: count)
        CTRunGetGlyphs(run, CFRange(location: 0, length: 0), &glyphs)
        ids.reserveCapacity(ids.count + count)
        for g in glyphs { ids.append(Int(g)) }
        if includePositions {
            var positions = [CGPoint](repeating: .zero, count: count)
            CTRunGetPositions(run, CFRange(location: 0, length: 0), &positions)
            xs.reserveCapacity(xs.count + count)
            for p in positions { xs.append(Double(p.x)) }
        }
    }
    return (ids, xs, elapsed)
}

// Optional env flags: CT_POSITIONS=1, CT_REPEATS=N, CT_ONLY_TAIL=K
let includePositions = ProcessInfo.processInfo.environment["CT_POSITIONS"] == "1"
let repeats = max(1, Int(ProcessInfo.processInfo.environment["CT_REPEATS"] ?? "1") ?? 1)
let onlyTail = Int(ProcessInfo.processInfo.environment["CT_ONLY_TAIL"] ?? "0") ?? 0

var results = [[String: Any]]()
for text in inputs {
    var timings = [Double]()
    var lastIds = [Int]()
    var lastXs = [Double]()
    for _ in 0..<repeats {
        let (ids, xs, ms) = shape(text, includePositions: includePositions)
        timings.append(ms)
        lastIds = ids
        lastXs = xs
    }
    timings.sort()
    let medianMs = timings[timings.count / 2]
    let outIds = (onlyTail > 0 && lastIds.count > onlyTail)
        ? Array(lastIds.suffix(onlyTail))
        : lastIds
    var entry: [String: Any] = [
        "count": lastIds.count,
        "ms": medianMs,
        "ids": outIds,
    ]
    if includePositions {
        entry["x"] = (onlyTail > 0 && lastXs.count > onlyTail)
            ? Array(lastXs.suffix(onlyTail))
            : lastXs
    }
    results.append(entry)
}
let out = try JSONSerialization.data(withJSONObject: results)
FileHandle.standardOutput.write(out)
FileHandle.standardOutput.write(Data([0x0a]))
