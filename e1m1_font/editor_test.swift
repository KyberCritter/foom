// Copyright (c) 2026 Scott Ratchford. MIT license (see LICENSE).
//
// Offscreen AppKit NSTextView verification harness for FOOM E1M1.
// Registers the font at process scope only (never ~/Library/Fonts), never
// orders any window on screen, and never touches NSPasteboard.general.
//
// Usage:
//   editor_test FONT.ttf CONFIG.json

import AppKit
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

struct MilestoneSpec: Codable {
    let label: String
    let tick: Int
}

struct Config: Codable {
    let psName: String
    let familyName: String
    let fontSize: Double
    let fullCmds: String
    let deathCmds: String
    let milestones: [MilestoneSpec]
    let outDir: String
    let dumpPngs: Bool
    let rtfPath: String?
}

struct SnapshotResult: Codable {
    let label: String
    let textLen: Int
    let width: Int
    let height: Int
    let nontransparent: Int
    let nonwhite: Int
    let uniqueColors: Int
    let rawPath: String
    let pngPath: String?
}

struct ShapeResult: Codable {
    let label: String
    let ids: [UInt16]
    let advances: [Double]
    let totalAdvance: Double
    let colrLayerCounts: [Int]
    let layoutManagerGlyphCount: Int
    let ms: Double
}

struct RtfCheckResult: Codable {
    let string: String
    let fontPSName: String
    let fontFamilyName: String
    let fontSize: Double
    let snapshot: SnapshotResult
}

struct Report: Codable {
    let registered: Bool
    let resolvedPSName: String
    let resolvedFamilyName: String
    let colrTableBytes: Int
    let colrBaseGlyphCount: Int
    let snapshots: [SnapshotResult]
    let shapes: [ShapeResult]
    let clearVerified: Bool
    let pasteMethod: String
    let rtfCheck: RtfCheckResult?
}

func fail(_ msg: String) -> Never {
    fputs("editor_test error: \(msg)\n", stderr)
    exit(2)
}

func readUInt16BE(_ data: Data, at offset: Int) -> UInt16 {
    let b0 = UInt16(data[data.startIndex + offset])
    let b1 = UInt16(data[data.startIndex + offset + 1])
    return (b0 << 8) | b1
}

func readUInt32BE(_ data: Data, at offset: Int) -> UInt32 {
    let b0 = UInt32(data[data.startIndex + offset])
    let b1 = UInt32(data[data.startIndex + offset + 1])
    let b2 = UInt32(data[data.startIndex + offset + 2])
    let b3 = UInt32(data[data.startIndex + offset + 3])
    return (b0 << 24) | (b1 << 16) | (b2 << 8) | b3
}

/// Parse COLRv0 BaseGlyphRecords directly from CoreText's copy of the COLR table.
func parseCOLRv0LayerCounts(ctFont: CTFont) -> (tableBytes: Int, counts: [UInt16: Int]) {
    guard let cfData = CTFontCopyTable(ctFont, CTFontTableTag(kCTFontTableCOLR), []) else {
        fail("CoreText returned nil for COLR table")
    }
    let data = cfData as Data
    guard data.count >= 14 else {
        fail("COLR table too short: \(data.count)")
    }
    let version = readUInt16BE(data, at: 0)
    guard version == 0 else {
        fail("Expected COLRv0 (version 0), got version \(version)")
    }
    let numBase = Int(readUInt16BE(data, at: 2))
    let baseOffset = Int(readUInt32BE(data, at: 4))
    guard baseOffset + numBase * 6 <= data.count else {
        fail("COLRv0 BaseGlyphRecords out of bounds")
    }
    var counts = [UInt16: Int](minimumCapacity: numBase)
    for i in 0..<numBase {
        let off = baseOffset + i * 6
        let gid = readUInt16BE(data, at: off)
        let numLayers = Int(readUInt16BE(data, at: off + 4))
        counts[gid] = numLayers
    }
    return (data.count, counts)
}

let viewWidth = 544
let viewHeight = 352
let insetX: CGFloat = 16
let insetY: CGFloat = 16

func makeOffscreenTextView(font: NSFont) -> (NSWindow, NSTextView) {
    let rect = NSRect(x: 0, y: 0, width: viewWidth, height: viewHeight)
    let window = NSWindow(
        contentRect: rect,
        styleMask: [.borderless],
        backing: .buffered,
        defer: false
    )
    window.isReleasedWhenClosed = false
    window.backgroundColor = .white

    let textView = NSTextView(frame: rect)
    // Opt into TextKit 1 deterministically for layoutManager glyph inspection.
    _ = textView.layoutManager
    textView.isEditable = true
    textView.isSelectable = true
    textView.isRichText = true
    textView.usesRuler = false
    textView.usesFontPanel = false
    textView.drawsBackground = true
    textView.backgroundColor = .white
    textView.isAutomaticQuoteSubstitutionEnabled = false
    textView.isAutomaticDashSubstitutionEnabled = false
    textView.isAutomaticTextReplacementEnabled = false
    textView.isAutomaticSpellingCorrectionEnabled = false
    textView.isContinuousSpellCheckingEnabled = false
    textView.isGrammarCheckingEnabled = false
    textView.isAutomaticLinkDetectionEnabled = false
    textView.smartInsertDeleteEnabled = false
    textView.insertionPointColor = .clear
    textView.textContainerInset = NSSize(width: insetX, height: insetY)
    if let tc = textView.textContainer {
        tc.lineFragmentPadding = 0
        tc.widthTracksTextView = false
        tc.containerSize = NSSize(width: 200_000, height: 200_000)
    }
    textView.font = font
    textView.typingAttributes = [
        .font: font,
        .foregroundColor: NSColor.black,
    ]
    window.contentView = textView
    // Do NOT order window front; never disturb user GUI windows.
    return (window, textView)
}

func typeChar(_ textView: NSTextView, _ ch: Character) {
    let s = String(ch)
    let rng = textView.selectedRange()
    textView.insertText(s, replacementRange: rng)
    if let lm = textView.layoutManager, let tc = textView.textContainer {
        lm.ensureLayout(for: tc)
    }
}

func typeString(_ textView: NSTextView, _ s: String) {
    for ch in s {
        typeChar(textView, ch)
    }
}

func snapshot(
    _ textView: NSTextView,
    label: String,
    outDir: URL,
    dumpPng: Bool
) -> SnapshotResult {
    guard let lm = textView.layoutManager, let tc = textView.textContainer else {
        fail("Missing layoutManager or textContainer for \(label)")
    }
    lm.ensureLayout(for: tc)

    guard let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: viewWidth,
        pixelsHigh: viewHeight,
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: viewWidth * 4,
        bitsPerPixel: 32
    ) else {
        fail("Failed to allocate NSBitmapImageRep for \(label)")
    }
    rep.size = NSSize(width: viewWidth, height: viewHeight)

    guard let nsCtx = NSGraphicsContext(bitmapImageRep: rep) else {
        fail("Failed to create NSGraphicsContext for \(label)")
    }
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = nsCtx
    NSColor.white.setFill()
    NSRect(x: 0, y: 0, width: viewWidth, height: viewHeight).fill()
    textView.displayIgnoringOpacity(textView.bounds, in: nsCtx)
    nsCtx.flushGraphics()
    NSGraphicsContext.restoreGraphicsState()

    guard let dataPtr = rep.bitmapData else {
        fail("bitmapData is nil for \(label)")
    }
    let byteCount = viewWidth * viewHeight * 4
    let rawBytes = Data(bytes: dataPtr, count: byteCount)
    let rawURL = outDir.appendingPathComponent("\(label).rgba")
    do {
        try rawBytes.write(to: rawURL)
    } catch {
        fail("Failed writing raw RGBA \(rawURL.path): \(error)")
    }

    var pngPath: String? = nil
    if dumpPng, let cgImg = rep.cgImage {
        let pngURL = outDir.appendingPathComponent("\(label).png")
        if let dest = CGImageDestinationCreateWithURL(
            pngURL as CFURL,
            UTType.png.identifier as CFString,
            1,
            nil
        ) {
            CGImageDestinationAddImage(dest, cgImg, nil)
            CGImageDestinationFinalize(dest)
            pngPath = pngURL.path
        }
    }

    var nontransparent = 0
    var nonwhite = 0
    var colors = Set<UInt32>()
    let buf = UnsafeBufferPointer<UInt8>(start: dataPtr, count: byteCount)
    var i = 0
    while i < byteCount {
        let r = buf[i]
        let g = buf[i + 1]
        let b = buf[i + 2]
        let a = buf[i + 3]
        if a > 0 {
            nontransparent += 1
            if r < 250 || g < 250 || b < 250 {
                nonwhite += 1
            }
            let packed = (UInt32(r) << 24) | (UInt32(g) << 16) | (UInt32(b) << 8) | UInt32(a)
            colors.insert(packed)
        }
        i += 4
    }

    return SnapshotResult(
        label: label,
        textLen: textView.string.count,
        width: viewWidth,
        height: viewHeight,
        nontransparent: nontransparent,
        nonwhite: nonwhite,
        uniqueColors: colors.count,
        rawPath: rawURL.path,
        pngPath: pngPath
    )
}

func shapeWithCoreText(
    label: String,
    textView: NSTextView,
    ctFont1024: CTFont,
    colrCounts: [UInt16: Int]
) -> ShapeResult {
    guard let lm = textView.layoutManager, let tc = textView.textContainer else {
        fail("Missing layoutManager for shaping \(label)")
    }
    lm.ensureLayout(for: tc)
    let lmGlyphCount = lm.numberOfGlyphs

    // Shape the exact string from the NSTextView using CoreText at UPM=1024
    // so advance units compare 1:1 with HarfBuzz font units.
    let text = textView.string
    let attr = NSAttributedString(
        string: text,
        attributes: [NSAttributedString.Key(kCTFontAttributeName as String): ctFont1024]
    )
    let t0 = DispatchTime.now().uptimeNanoseconds
    let line = CTLineCreateWithAttributedString(attr)
    let t1 = DispatchTime.now().uptimeNanoseconds
    let ms = Double(t1 - t0) / 1_000_000.0

    var ids: [UInt16] = []
    var advs: [Double] = []
    var layerCounts: [Int] = []
    var totalAdv = 0.0
    for item in CTLineGetGlyphRuns(line) as NSArray {
        let run = item as! CTRun
        let n = CTRunGetGlyphCount(run)
        var glyphs = [CGGlyph](repeating: 0, count: n)
        var advances = [CGSize](repeating: .zero, count: n)
        CTRunGetGlyphs(run, CFRange(location: 0, length: 0), &glyphs)
        CTRunGetAdvances(run, CFRange(location: 0, length: 0), &advances)
        for idx in 0..<n {
            let gid = UInt16(glyphs[idx])
            let ax = Double(advances[idx].width)
            ids.append(gid)
            advs.append(ax)
            layerCounts.append(colrCounts[gid] ?? 0)
            totalAdv += ax
        }
    }
    return ShapeResult(
        label: label,
        ids: ids,
        advances: advs,
        totalAdvance: totalAdv,
        colrLayerCounts: layerCounts,
        layoutManagerGlyphCount: lmGlyphCount,
        ms: ms
    )
}

guard CommandLine.arguments.count == 3 else {
    fail("usage: editor_test FONT.ttf CONFIG.json")
}
let fontPath = CommandLine.arguments[1]
let configPath = CommandLine.arguments[2]

let configData = try Data(contentsOf: URL(fileURLWithPath: configPath))
let config = try JSONDecoder().decode(Config.self, from: configData)
let outDir = URL(fileURLWithPath: config.outDir, isDirectory: true)
try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)

// Process-scoped font registration ONLY (never ~/Library/Fonts or .session)
let fontURL = URL(fileURLWithPath: fontPath) as CFURL
var regError: Unmanaged<CFError>?
let registered = CTFontManagerRegisterFontsForURL(fontURL, .process, &regError)
guard registered else {
    let desc = regError.map { String(describing: $0.takeRetainedValue()) } ?? "unknown"
    fail("CTFontManagerRegisterFontsForURL(.process) failed: \(desc)")
}
defer {
    var unregError: Unmanaged<CFError>?
    _ = CTFontManagerUnregisterFontsForURL(fontURL, .process, &unregError)
}

guard let nsFont = NSFont(name: config.psName, size: CGFloat(config.fontSize)) else {
    fail("NSFont(name: \(config.psName), size: \(config.fontSize)) returned nil")
}
guard let nsFont1024 = NSFont(name: config.psName, size: 1024.0) else {
    fail("NSFont(name: \(config.psName), size: 1024.0) returned nil")
}
let resolvedPS = CTFontCopyPostScriptName(nsFont as CTFont) as String
let resolvedFamily = CTFontCopyFamilyName(nsFont as CTFont) as String
guard resolvedPS == config.psName else {
    fail("Font PS name mismatch: expected \(config.psName), got \(resolvedPS)")
}

let (colrTableBytes, colrCounts) = parseCOLRv0LayerCounts(ctFont: nsFont as CTFont)

var snapshots: [SnapshotResult] = []
var shapes: [ShapeResult] = []

let fullChars = Array(config.fullCmds)
var milestonesByTick = [Int: [String]]()
for m in config.milestones {
    milestonesByTick[m.tick, default: []].append(m.label)
}

// 1. Live character-by-character typing across the full 77-tick playthrough
let (liveWin, liveTV) = makeOffscreenTextView(font: nsFont)
_ = liveWin
typeChar(liveTV, "^")
if let labels = milestonesByTick[0] {
    for lbl in labels {
        snapshots.append(snapshot(liveTV, label: lbl, outDir: outDir, dumpPng: config.dumpPngs))
        shapes.append(shapeWithCoreText(label: lbl, textView: liveTV, ctFont1024: nsFont1024 as CTFont, colrCounts: colrCounts))
    }
}
for (idx, ch) in fullChars.enumerated() {
    let t = idx + 1
    typeChar(liveTV, ch)
    if let labels = milestonesByTick[t] {
        for lbl in labels {
            snapshots.append(snapshot(liveTV, label: lbl, outDir: outDir, dumpPng: config.dumpPngs))
            shapes.append(shapeWithCoreText(label: lbl, textView: liveTV, ctFont1024: nsFont1024 as CTFont, colrCounts: colrCounts))
        }
    }
}
guard liveTV.string == "^" + config.fullCmds else {
    fail("Live NSTextView string mismatch after typing full playthrough")
}

// 2. Full clear + fresh retype of t=77 (win)
liveTV.selectAll(nil)
liveTV.delete(nil)
let clearVerified = liveTV.string.isEmpty
guard clearVerified else {
    fail("selectAll + delete failed to clear NSTextView")
}
liveTV.font = nsFont
liveTV.typingAttributes = [.font: nsFont, .foregroundColor: NSColor.black]
typeChar(liveTV, "^")
typeString(liveTV, config.fullCmds)
guard liveTV.string == "^" + config.fullCmds else {
    fail("Retype string mismatch")
}
snapshots.append(snapshot(liveTV, label: "retype_win", outDir: outDir, dumpPng: config.dumpPngs))

// 3. Backspace rollback from t=19 (fire_flash) -> t=18 (door1_open) -> t=16 (door1_closed)
let (bsWin, bsTV) = makeOffscreenTextView(font: nsFont)
_ = bsWin
let prefix19 = String(fullChars.prefix(19))
typeChar(bsTV, "^")
typeString(bsTV, prefix19)
snapshots.append(snapshot(bsTV, label: "bs_t19_fire_flash", outDir: outDir, dumpPng: config.dumpPngs))

bsTV.deleteBackward(nil) // -> t=18
guard bsTV.string == "^" + String(fullChars.prefix(18)) else {
    fail("Backspace t=19 -> t=18 string mismatch")
}
snapshots.append(snapshot(bsTV, label: "bs_t18_door1_open", outDir: outDir, dumpPng: config.dumpPngs))

bsTV.deleteBackward(nil) // -> t=17
bsTV.deleteBackward(nil) // -> t=16
guard bsTV.string == "^" + String(fullChars.prefix(16)) else {
    fail("Backspace t=18 -> t=16 string mismatch")
}
snapshots.append(snapshot(bsTV, label: "bs_t16_door1_closed", outDir: outDir, dumpPng: config.dumpPngs))

// 4. Bulk-paste full 77-tick playthrough into a fresh NSTextView in one atomic transaction
//    (avoids touching NSPasteboard.general or the pboard daemon in sandboxed runs)
let (pasteWin, pasteTV) = makeOffscreenTextView(font: nsFont)
_ = pasteWin
let fullText = "^" + config.fullCmds
pasteTV.insertText(fullText, replacementRange: pasteTV.selectedRange())
if let lm = pasteTV.layoutManager, let tc = pasteTV.textContainer {
    lm.ensureLayout(for: tc)
}
guard pasteTV.string == fullText else {
    fail("Bulk paste into fresh NSTextView failed (len=\(pasteTV.string.count))")
}
snapshots.append(snapshot(pasteTV, label: "paste_win", outDir: outDir, dumpPng: config.dumpPngs))

// 5. Player Death (hp_0) live-typed sequence in a fresh NSTextView
let (deadWin, deadTV) = makeOffscreenTextView(font: nsFont)
_ = deadWin
typeChar(deadTV, "^")
typeString(deadTV, config.deathCmds)
guard deadTV.string == "^" + config.deathCmds else {
    fail("Death sequence string mismatch")
}
snapshots.append(snapshot(deadTV, label: "death_hp0", outDir: outDir, dumpPng: config.dumpPngs))
shapes.append(shapeWithCoreText(label: "death_hp0", textView: deadTV, ctFont1024: nsFont1024 as CTFont, colrCounts: colrCounts))

// 6. Optional starter RTF load check in a fresh NSTextView
var rtfCheck: RtfCheckResult? = nil
if let rtfPath = config.rtfPath {
    let rtfURL = URL(fileURLWithPath: rtfPath)
    var docAttrs: NSDictionary? = nil
    let attrStr = try NSAttributedString(
        url: rtfURL,
        options: [.documentType: NSAttributedString.DocumentType.rtf],
        documentAttributes: &docAttrs
    )
    let (rtfWin, rtfTV) = makeOffscreenTextView(font: nsFont)
    _ = rtfWin
    rtfTV.textStorage?.setAttributedString(attrStr)
    guard let loadedFont = attrStr.attribute(.font, at: 0, effectiveRange: nil) as? NSFont else {
        fail("RTF did not contain a resolved NSFont at index 0")
    }
    let loadedPS = CTFontCopyPostScriptName(loadedFont as CTFont) as String
    let loadedFamily = CTFontCopyFamilyName(loadedFont as CTFont) as String
    let loadedSnap = snapshot(rtfTV, label: "rtf_spawn", outDir: outDir, dumpPng: config.dumpPngs)
    rtfCheck = RtfCheckResult(
        string: rtfTV.string,
        fontPSName: loadedPS,
        fontFamilyName: loadedFamily,
        fontSize: Double(loadedFont.pointSize),
        snapshot: loadedSnap
    )
}

let report = Report(
    registered: registered,
    resolvedPSName: resolvedPS,
    resolvedFamilyName: resolvedFamily,
    colrTableBytes: colrTableBytes,
    colrBaseGlyphCount: colrCounts.count,
    snapshots: snapshots,
    shapes: shapes,
    clearVerified: clearVerified,
    pasteMethod: "atomic_insertText",
    rtfCheck: rtfCheck
)
let outData = try JSONEncoder().encode(report)
print(String(data: outData, encoding: .utf8)!)
