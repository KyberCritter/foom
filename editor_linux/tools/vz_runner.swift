// Minimal Apple Virtualization.framework runner for a headless local Linux VM.
// Source-only; the compiled helper and VM images live in temporary directories.
//
// Build:
//   swiftc -O tools/vz_runner.swift -o build/vz_runner
// Run:
//   build/vz_runner --disk disk.raw --seed seed.iso --var-store efi.bin \
//       --console console.log --share /path/to/shared --timeout 1800
//
// No global installs, no GUI window, serial output goes to --console.

import Foundation
import Virtualization

func fail(_ message: String) -> Never {
    fputs("vz_runner: \(message)\n", stderr)
    exit(1)
}

struct Options {
    var disk = ""
    var seed = ""
    var varStore = ""
    var console = ""
    var share = ""
    var cpuCount = 4
    var memoryMB = 6144
    var timeout = 1800
}

var options = Options()
var args = Array(CommandLine.arguments.dropFirst())
while !args.isEmpty {
    let key = args.removeFirst()
    guard !args.isEmpty else { fail("missing value for \(key)") }
    let value = args.removeFirst()
    switch key {
    case "--disk": options.disk = value
    case "--seed": options.seed = value
    case "--var-store": options.varStore = value
    case "--console": options.console = value
    case "--share": options.share = value
    case "--cpus": options.cpuCount = Int(value) ?? options.cpuCount
    case "--memory-mb": options.memoryMB = Int(value) ?? options.memoryMB
    case "--timeout": options.timeout = Int(value) ?? options.timeout
    default: fail("unknown option \(key)")
    }
}
if options.disk.isEmpty || options.seed.isEmpty || options.varStore.isEmpty || options.console.isEmpty {
    fail("required: --disk --seed --var-store --console")
}

let fm = FileManager.default
let diskURL = URL(fileURLWithPath: options.disk).standardizedFileURL
let seedURL = URL(fileURLWithPath: options.seed).standardizedFileURL
let varStoreURL = URL(fileURLWithPath: options.varStore).standardizedFileURL
let consoleURL = URL(fileURLWithPath: options.console).standardizedFileURL
for url in [diskURL, seedURL] where !fm.fileExists(atPath: url.path) {
    fail("missing file \(url.path)")
}

let variableStore: VZEFIVariableStore
do {
    if fm.fileExists(atPath: varStoreURL.path) {
        variableStore = VZEFIVariableStore(url: varStoreURL)
    } else {
        variableStore = try VZEFIVariableStore(
            creatingVariableStoreAt: varStoreURL,
            options: VZEFIVariableStore.InitializationOptions()
        )
    }
} catch {
    fail("EFI variable store: \(error)")
}

let bootLoader = VZEFIBootLoader()
bootLoader.variableStore = variableStore

let configuration = VZVirtualMachineConfiguration()
configuration.bootLoader = bootLoader
configuration.cpuCount = options.cpuCount
configuration.memorySize = UInt64(options.memoryMB) * 1024 * 1024

let platform = VZGenericPlatformConfiguration()
platform.machineIdentifier = VZGenericMachineIdentifier()
configuration.platform = platform

do {
    let diskAttachment = try VZDiskImageStorageDeviceAttachment(url: diskURL, readOnly: false)
    let seedAttachment = try VZDiskImageStorageDeviceAttachment(url: seedURL, readOnly: true)
    configuration.storageDevices = [
        VZVirtioBlockDeviceConfiguration(attachment: diskAttachment),
        VZVirtioBlockDeviceConfiguration(attachment: seedAttachment),
    ]
} catch {
    fail("disk attachment: \(error)")
}

let network = VZVirtioNetworkDeviceConfiguration()
network.attachment = VZNATNetworkDeviceAttachment()
configuration.networkDevices = [network]
configuration.entropyDevices = [VZVirtioEntropyDeviceConfiguration()]

if !options.share.isEmpty {
    let shareURL = URL(fileURLWithPath: options.share).standardizedFileURL
    let shared = VZSharedDirectory(url: shareURL, readOnly: false)
    let share = VZSingleDirectoryShare(directory: shared)
    let fs = VZVirtioFileSystemDeviceConfiguration(tag: "hostshare")
    fs.share = share
    configuration.directorySharingDevices = [fs]
}

if !fm.fileExists(atPath: consoleURL.path) {
    fm.createFile(atPath: consoleURL.path, contents: nil)
}
guard let consoleHandle = try? FileHandle(forWritingTo: consoleURL) else {
    fail("cannot open console log \(consoleURL.path)")
}
let serial = VZVirtioConsoleDeviceSerialPortConfiguration()
serial.attachment = VZFileHandleSerialPortAttachment(
    fileHandleForReading: nil,
    fileHandleForWriting: consoleHandle
)
configuration.serialPorts = [serial]

do {
    try configuration.validate()
} catch {
    fail("configuration validation: \(error)")
}

final class Delegate: NSObject, VZVirtualMachineDelegate {
    func guestDidStop(_ virtualMachine: VZVirtualMachine) {
        print("vz_runner: guest stopped")
        fflush(stdout)
        exit(0)
    }

    func virtualMachine(_ virtualMachine: VZVirtualMachine, didStopWithError error: Error) {
        fputs("vz_runner: stopped with error: \(error)\n", stderr)
        fflush(stderr)
        exit(1)
    }
}

let machine = VZVirtualMachine(configuration: configuration)
let delegate = Delegate()
machine.delegate = delegate

print("vz_runner: starting VM (cpus=\(options.cpuCount), memory=\(options.memoryMB) MiB, timeout=\(options.timeout)s)")
fflush(stdout)
machine.start { result in
    switch result {
    case .success:
        print("vz_runner: VM running")
        fflush(stdout)
    case .failure(let error):
        fail("VM start failed: \(error)")
    }
}

DispatchQueue.main.asyncAfter(deadline: .now() + .seconds(options.timeout)) {
    print("vz_runner: timeout reached; requesting stop")
    fflush(stdout)
    if machine.canRequestStop {
        do {
            try machine.requestStop()
            print("vz_runner: requested guest stop")
        } catch {
            fputs("vz_runner: requestStop error: \(error)\n", stderr)
        }
    } else if machine.canStop {
        machine.stop { _ in exit(0) }
    } else {
        exit(0)
    }
}
RunLoop.main.run()
