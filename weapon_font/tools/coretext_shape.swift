// CoreText shaping probe for the stock-GSUB pistol state-machine font.
// Shaper-level evidence only; not an editor test.
//
// Build:
//   swiftc -O tools/coretext_shape.swift -o build/coretext_shape
// Run (JSON request on stdin):
//   build/coretext_shape < request.json
//
// Request: {"font": "/abs/font.ttf", "cases": [{"id": "x", "text": "f.."}]}
// Response: {"osVersion": "...", "fontSize": 1000, "cases": [{"id": "x",
//            "text": "f..", "width": ..., "runs": [{"glyphs": [...],
//            "advances": [...], "clusters": [...], "fontName": "..."}]}]}

import CoreText
import Foundation

struct RequestCase: Decodable {
    let id: String
    let text: String
}

struct Request: Decodable {
    let font: String
    let cases: [RequestCase]
}

struct RunResult: Encodable {
    let glyphs: [Int]
    let advances: [Double]
    let clusters: [Int]
    let fontName: String
}

struct CaseResult: Encodable {
    let id: String
    let text: String
    let width: Double
    let runs: [RunResult]
}

struct Response: Encodable {
    let osVersion: String
    let fontSize: Double
    let cases: [CaseResult]
}

func shapeRun(_ run: CTRun) -> RunResult {
    let count = CTRunGetGlyphCount(run)
    var glyphs = [CGGlyph](repeating: 0, count: count)
    var advances = [CGSize](repeating: .zero, count: count)
    var indices = [CFIndex](repeating: 0, count: count)
    let range = CFRange(location: 0, length: count)
    CTRunGetGlyphs(run, range, &glyphs)
    CTRunGetAdvances(run, range, &advances)
    CTRunGetStringIndices(run, range, &indices)

    var fontName = ""
    let attrs = CTRunGetAttributes(run) as NSDictionary
    if let value = attrs[kCTFontAttributeName as String] {
        fontName = CTFontCopyPostScriptName(value as! CTFont) as String
    }
    return RunResult(
        glyphs: glyphs.map { Int($0) },
        advances: advances.map { Double($0.width) },
        clusters: indices.map { Int($0) },
        fontName: fontName
    )
}

func shape(fontPath: String, text: String) -> (Double, [RunResult]) {
    let url = URL(fileURLWithPath: fontPath)
    guard let descriptors = CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as? [CTFontDescriptor],
          let descriptor = descriptors.first else {
        fputs("CoreText could not load font \(fontPath)\n", stderr)
        exit(2)
    }
    let fontSize: CGFloat = 1000.0
    let font = CTFontCreateWithFontDescriptor(descriptor, fontSize, nil)
    let attrs: [NSAttributedString.Key: Any] = [
        NSAttributedString.Key(kCTFontAttributeName as String): font,
        NSAttributedString.Key(kCTLanguageAttributeName as String): "en",
    ]
    let line = CTLineCreateWithAttributedString(
        NSAttributedString(string: text, attributes: attrs)
    )
    let runs = (CTLineGetGlyphRuns(line) as! [CTRun]).map(shapeRun)
    return (Double(CTLineGetTypographicBounds(line, nil, nil, nil)), runs)
}

let input = FileHandle.standardInput.readDataToEndOfFile()
let request: Request
do {
    request = try JSONDecoder().decode(Request.self, from: input)
} catch {
    fputs("Invalid JSON request: \(error)\n", stderr)
    exit(2)
}
let fontPath = URL(fileURLWithPath: request.font).standardizedFileURL.path
var cases: [CaseResult] = []
for item in request.cases {
    let (width, runs) = shape(fontPath: fontPath, text: item.text)
    cases.append(CaseResult(id: item.id, text: item.text, width: width, runs: runs))
}
let response = Response(
    osVersion: ProcessInfo.processInfo.operatingSystemVersionString,
    fontSize: 1000.0,
    cases: cases
)
let encoder = JSONEncoder()
encoder.outputFormatting = [.sortedKeys]
FileHandle.standardOutput.write(try encoder.encode(response))
