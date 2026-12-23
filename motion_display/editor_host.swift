// Copyright (c) 2026 Scott Ratchford. MIT license (see LICENSE).
//
// Small host helpers for motion_display/textedit_probe.py.
// Usage:
//   swift editor_host.swift register FONT.ttf   # register .session, wait for a line, unregister
//   swift editor_host.swift unregister FONT.ttf # unregister that exact file from the session
//   swift editor_host.swift lookup PS_NAME      # resolve a PostScript name in this session
//   swift editor_host.swift open RTF.rtf        # open a new TextEdit instance, hold its
//                                               # NSRunningApplication, terminate it on a line
//   swift editor_host.swift windows             # list on-screen TextEdit windows with owner PID
//   swift editor_host.swift trust               # AX trust and screen-capture preflight (no prompt)
//   swift editor_host.swift aecheck             # AppleEvents preflight for TextEdit (no prompt)

import AppKit
import ApplicationServices
import Carbon
import CoreGraphics
import CoreText
import Foundation

let arguments = CommandLine.arguments
func fail(_ message: String) -> Never {
    fputs(message + "\n", stderr)
    exit(2)
}

guard arguments.count >= 2 else { fail("missing helper mode") }
switch arguments[1] {
case "register":
    guard arguments.count == 3 else { fail("usage: register FONT.ttf") }
    let url = URL(fileURLWithPath: arguments[2]) as CFURL
    var error: Unmanaged<CFError>?
    let ok = CTFontManagerRegisterFontsForURL(url, .session, &error)
    if ok {
        print("REGISTERED")
    } else {
        let message = error.map { String(describing: $0.takeRetainedValue()) } ?? "unknown"
        print("ERROR \(message)")
    }
    fflush(stdout)
    _ = readLine()
    if ok {
        var unregisterError: Unmanaged<CFError>?
        let removed = CTFontManagerUnregisterFontsForURL(url, .session, &unregisterError)
        print("UNREGISTERED \(removed)")
    } else {
        print("UNREGISTERED false")
    }
    fflush(stdout)

case "unregister":
    guard arguments.count == 3 else { fail("usage: unregister FONT.ttf") }
    let url = URL(fileURLWithPath: arguments[2]) as CFURL
    var error: Unmanaged<CFError>?
    let removed = CTFontManagerUnregisterFontsForURL(url, .session, &error)
    print("UNREGISTERED \(removed)")
    fflush(stdout)

case "lookup":
    guard arguments.count == 3 else { fail("usage: lookup PS_NAME") }
    let font = CTFontCreateWithName(arguments[2] as CFString, 24, nil)
    print(CTFontCopyPostScriptName(font) as String)
    print(CTFontCopyFamilyName(font) as String)

case "open":
    guard arguments.count == 3 else { fail("usage: open RTF.rtf") }
    let fileURL = URL(fileURLWithPath: arguments[2])
    let appURL = URL(fileURLWithPath: "/System/Applications/TextEdit.app")
    guard let appBundle = Bundle(url: appURL), appBundle.bundleIdentifier == "com.apple.TextEdit" else {
        fail("system TextEdit bundle not found or unexpected identifier")
    }
    let configuration = NSWorkspace.OpenConfiguration()
    configuration.createsNewApplicationInstance = true
    configuration.activates = true
    var launched: NSRunningApplication?
    var openError: Error?
    var finished = false
    NSWorkspace.shared.open([fileURL], withApplicationAt: appURL, configuration: configuration) { app, error in
        launched = app
        openError = error
        finished = true
    }
    let openDeadline = Date().addingTimeInterval(30)
    while !finished && Date() < openDeadline {
        RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05))
    }
    guard finished, openError == nil, let app = launched else {
        let message = openError.map { String(describing: $0) } ?? "open timed out"
        let failure: [String: Any] = ["error": message]
        let data = try! JSONSerialization.data(withJSONObject: failure, options: [.sortedKeys])
        print(String(data: data, encoding: .utf8)!)
        fflush(stdout)
        exit(1)
    }
    let pid = app.processIdentifier
    let launchedInfo: [String: Any] = [
        "pid": Int(pid),
        "bundleIdentifier": app.bundleIdentifier ?? "",
        "localizedName": app.localizedName ?? "",
        "bundleURL": app.bundleURL?.path ?? "",
    ]
    let launchedData = try! JSONSerialization.data(withJSONObject: launchedInfo, options: [.sortedKeys])
    print(String(data: launchedData, encoding: .utf8)!)
    fflush(stdout)

    // The caller holds this helper open during screenshot capture.  A line on
    // stdin requests normal termination of this exact NSRunningApplication
    // instance; no PID lookup, signal, or forced termination is used.
    _ = readLine()
    let requested = app.terminate()
    let terminateDeadline = Date().addingTimeInterval(20)
    while !app.isTerminated && Date() < terminateDeadline {
        RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05))
    }
    let terminationInfo: [String: Any] = [
        "pid": Int(pid),
        "terminateRequested": requested,
        "isTerminated": app.isTerminated,
    ]
    let terminationData = try! JSONSerialization.data(withJSONObject: terminationInfo, options: [.sortedKeys])
    print(String(data: terminationData, encoding: .utf8)!)
    fflush(stdout)

case "windows":
    let list = CGWindowListCopyWindowInfo(
        [.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID
    ) as? [[String: Any]] ?? []
    for window in list {
        let owner = window[kCGWindowOwnerName as String] as? String ?? ""
        if owner != "TextEdit" { continue }
        let record: [String: Any] = [
            "id": window[kCGWindowNumber as String] as? Int ?? -1,
            "name": window[kCGWindowName as String] as? String ?? "",
            "layer": window[kCGWindowLayer as String] as? Int ?? -1,
            "pid": window[kCGWindowOwnerPID as String] as? Int ?? -1,
            "bounds": window[kCGWindowBounds as String] as? [String: Any] ?? [:],
        ]
        let data = try! JSONSerialization.data(withJSONObject: record, options: [.sortedKeys])
        print(String(data: data, encoding: .utf8)!)
    }

case "trust":
    print("AXIsProcessTrusted=\(AXIsProcessTrusted())")
    if #available(macOS 10.15, *) {
        print("CGPreflightScreenCaptureAccess=\(CGPreflightScreenCaptureAccess())")
    }

case "aecheck":
    // askUserIfNeeded is false: this only reports whether AppleEvents would prompt.
    let bundleID = "com.apple.TextEdit"
    let data = bundleID.data(using: .utf8)!
    var target = AEAddressDesc()
    let created = data.withUnsafeBytes { raw in
        AECreateDesc(typeApplicationBundleID, raw.baseAddress, data.count, &target)
    }
    if created != noErr {
        print("AECreateDescError=\(created)")
        exit(0)
    }
    let status = AEDeterminePermissionToAutomateTarget(
        &target, AEEventClass(0x61657674), AEEventID(kAEOpenApplication), false
    )
    print("AppleEventsPermissionStatus=\(status)")
    AEDisposeDesc(&target)

default:
    fail("unknown helper mode \(arguments[1])")
}
