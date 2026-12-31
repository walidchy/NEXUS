// What a program that is running learns of the right to work in others, while it is given. Built like NEXUS: a program with
// a window's life of its own (a run loop), and inside it a service that has none. A trial, not a part of NEXUS.
import AppKit
import ApplicationServices

let me = ProcessInfo.processInfo
let way = me.arguments.count > 1 ? me.arguments[1] : "app"
let folder = me.environment["PROBE"] ?? "/tmp/probe"
let began = Date()

func constant(_ name: String) -> CFString? {
    guard let library = dlopen("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices", RTLD_NOW),
          let place = dlsym(library, name) else { return nil }
    return place.assumingMemoryBound(to: CFString.self).pointee
}
let target = constant("kAXTrustedCheckOptionTargetBundleIdentifier"), everything = constant("kAXTrustedCheckTargetAllApplications")

func everywhere() -> String {
    guard let target, let everything else { return "-" }
    return AXIsProcessTrustedWithOptions([target: everything] as CFDictionary) ? "yes" : "no"
}
func only(_ bundle: String) -> String {
    guard let target else { return "-" }
    return AXIsProcessTrustedWithOptions([target: bundle] as CFDictionary) ? "yes" : "no"
}
/// A real question to another program. 0 is an answer, -25211 is “not allowed”.
func asks(_ bundle: String) -> Int32 {
    guard let one = NSRunningApplication.runningApplications(withBundleIdentifier: bundle).first else { return 1 }
    var value: CFTypeRef?
    return AXUIElementCopyAttributeValue(AXUIElementCreateApplication(one.processIdentifier), kAXRoleAttribute as CFString, &value).rawValue
}
func state(_ who: String) -> String {
    let flag = AXIsProcessTrusted()
    return String(format: "%6.1f %@ trusted=%@ all=%@ finder-only=%@ dock=%d finder=%d textedit=%d post=%@ screen=%@",
        Date().timeIntervalSince(began), who, flag ? "YES" : "no", everywhere(), only("com.apple.finder"), asks("com.apple.dock"), asks("com.apple.finder"),
        asks("com.apple.TextEdit"), CGPreflightPostEventAccess() ? "yes" : "no", CGPreflightScreenCaptureAccess() ? "yes" : "no")
}
let lock = NSLock()
func write(_ line: String) {
    lock.lock(); defer { lock.unlock() }
    let file = folder + "/" + way + ".log"
    if !FileManager.default.fileExists(atPath: file) { FileManager.default.createFile(atPath: file, contents: nil) }
    if let out = FileHandle(forWritingAtPath: file) { out.seekToEndOfFile(); out.write((line + "\n").data(using: .utf8)!); try? out.close() }
}
func fresh() -> String {
    let one = Process(); let pipe = Pipe()
    one.executableURL = URL(fileURLWithPath: me.arguments[0]); one.arguments = ["once"]; one.standardOutput = pipe
    do { try one.run() } catch { return "no fresh process: \(error)" }
    let said = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""; one.waitUntilExit()
    return said.trimmingCharacters(in: .whitespacesAndNewlines)
}
/// An order from outside is a file with this name. It is done once.
func ordered(_ what: String) -> Bool {
    let file = folder + "/" + what
    guard FileManager.default.fileExists(atPath: file) else { return false }
    try? FileManager.default.removeItem(atPath: file); return true
}
func key(_ code: CGKeyCode) {
    for down in [true, false] { CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)?.post(tap: .cghidEventTap); usleep(30000) }
}

switch way {
case "once":
    print(state("fresh"))
case "service":
    write("service, macOS \(me.operatingSystemVersionString), constants \(String(describing: target)) \(String(describing: everything))")
    var round = 0
    while true {
        write(state("service"))
        if round % 3 == 0 { write(fresh()) }
        if ordered("ask") { write("asked: \(AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue(): true] as CFDictionary))") }
        if ordered("ask-all"), let target, let everything {
            write("asked for all: \(AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue(): true, target: everything] as CFDictionary))")
        }
        if ordered("ask-screen") { write("asked for the screen: \(CGRequestScreenCaptureAccess())") }
        if ordered("type") { key(40); write("typed a k") }
        if ordered("loop") { CFRunLoopRunInMode(.defaultMode, 0.5, false); write("ran the loop for a moment") }
        round += 1; Thread.sleep(forTimeInterval: 1)
    }
default:
    let app = NSApplication.shared; app.setActivationPolicy(.accessory)
    let service = Process(); service.executableURL = Bundle.main.url(forResource: "probe-service", withExtension: nil); service.arguments = ["service"]
    do { try service.run() } catch { write("no service: \(error)") }
    write("app, macOS \(me.operatingSystemVersionString)")
    Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { _ in write(state("app")) }
    NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.willPowerOffNotification, object: nil, queue: nil) { _ in service.terminate() }
    app.run()
}
