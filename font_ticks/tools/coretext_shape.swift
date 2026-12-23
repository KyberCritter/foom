// CoreText shaping probe for TickTags Prototype.
//
// This helper only asks the system OpenType shaper (CoreText) for glyph IDs,
// advances and string indices. It is not an editor test: it does not model
// NSTextView/TextEdit/WKWebView layout, IME composition, line wrapping,
// fallback, caret movement or copy/paste.
//
// Build:
//   swiftc -O tools/coretext_shape.swift -o build/coretext_shape
// Run (JSON request on stdin):
//   build/coretext_shape < request.json
//
// Request:
//   {"font": "/abs/path/TickTags.ttf", "cases": [{"id": "x", "text": "w..f"}]}
// Response:
//   {"osVersion": "...", "fontSize": 1000, "cases": [{"id": "x", "runs": [...],
//                                    "width": ...}]}
// Each run contains glyphs (font glyph IDs), advances, positions, clusters
// (UTF-16 string indices), fontName and advanceWidth.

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
    let positions: [Double]
    let clusters: [Int]
    let fontName: String
    let advanceWidth: Double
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

func shapeRun(_ run: CTRun, fontSize: Double) -> RunResult {
    let count = CTRunGetGlyphCount(run)
    var glyphs = [CGGlyph](repeating: 0, count: count)
    var advances = [CGSize](repeating: .zero, count: count)
    var positions = [CGPoint](repeating: .zero, count: count)
    var indices = [CFIndex](repeating: 0, count: count)
    let range = CFRange(location: 0, length: count)
    CTRunGetGlyphs(run, range, &glyphs)
    CTRunGetAdvances(run, range, &advances)
    CTRunGetPositions(run, range, &positions)
    CTRunGetStringIndices(run, range, &indices)

    var fontName = ""
    let attrs = CTRunGetAttributes(run) as NSDictionary
    if let runFont = attrs[kCTFontAttributeName as String] {
        let ctFont = runFont as! CTFont
        fontName = CTFontCopyPostScriptName(ctFont) as String
    }

    return RunResult(
        glyphs: glyphs.map { Int($0) },
        advances: advances.map { Double($0.width) },
        positions: positions.map { Double($0.x) },
        clusters: indices.map { Int($0) },
        fontName: fontName,
        advanceWidth: Double(CTRunGetTypographicBounds(run, range, nil, nil, nil))
    )
}

func shape(fontPath: String, text: String) -> (Double, [RunResult]) {
    let url = URL(fileURLWithPath: fontPath)
    guard let descriptors = CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as? [CTFontDescriptor],
          let descriptor = descriptors.first else {
        fputs("CoreText could not create a font descriptor for \(fontPath)\n", stderr)
        exit(2)
    }

    // 1000 points = one point per font unit for this 1000-UPM font. The test
    // divides advances by (fontSize / upem) before comparing with HarfBuzz.
    let fontSize: CGFloat = 1000.0
    let font = CTFontCreateWithFontDescriptor(descriptor, fontSize, nil)
    let attrs: [NSAttributedString.Key: Any] = [
        NSAttributedString.Key(kCTFontAttributeName as String): font,
        NSAttributedString.Key(kCTLanguageAttributeName as String): "en",
    ]
    let attributed = NSAttributedString(string: text, attributes: attrs)
    let line = CTLineCreateWithAttributedString(attributed)
    let ctRuns = CTLineGetGlyphRuns(line) as! [CTRun]
    let runs = ctRuns.map { shapeRun($0, fontSize: Double(fontSize)) }
    let width = Double(CTLineGetTypographicBounds(line, nil, nil, nil))
    return (width, runs)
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
let osVersion = ProcessInfo.processInfo.operatingSystemVersionString
var results: [CaseResult] = []
for item in request.cases {
    let (width, runs) = shape(fontPath: fontPath, text: item.text)
    results.append(CaseResult(id: item.id, text: item.text, width: width, runs: runs))
}

let response = Response(osVersion: osVersion, fontSize: 1000.0, cases: results)
let encoder = JSONEncoder()
encoder.outputFormatting = [.sortedKeys]
let data = try encoder.encode(response)
FileHandle.standardOutput.write(data)
