import Foundation
import AppKit
import ApplicationServices

// The session keeps only native identity references between explicit requests.
struct DesktopReference {
    let pid: pid_t
    let bundle: String
    let launched: Date
    let window: AXUIElement?
}

// Desktop observation deliberately requests no AX title, document, URL or contents.
func observeDesktop(_ scope: String, _ nonce: String, _ follow: Bool,
                    _ reference: inout DesktopReference?) {
    func emit(_ status: String, _ fields: [String: Any] = [:]) {
        if status != "success" { reference = nil }
        var result = fields
        result["version"] = 1
        result["nonce"] = nonce
        result["scope"] = scope
        result["status"] = status
        if let data = try? JSONSerialization.data(withJSONObject: result),
           let output = String(data: data, encoding: .utf8) {
            print(output)
            fflush(stdout)
        }
    }

    func readDisplays() -> [[String: Any]]? {
        var ids = [CGDirectDisplayID](repeating: 0, count: 32)
        var count: UInt32 = 0
        guard CGGetActiveDisplayList(UInt32(ids.count), &ids, &count) == .success,
              count > 0, count < 32 else { return nil }
        let screensByID: [CGDirectDisplayID: NSScreen] = Dictionary(
            uniqueKeysWithValues: NSScreen.screens.compactMap { screen -> (CGDirectDisplayID, NSScreen)? in
                guard let number = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber
                else { return nil }
                return (CGDirectDisplayID(number.uint32Value), screen)
            }
        )
        return ids.prefix(Int(count)).sorted().map { id in
            let bounds = CGDisplayBounds(id)
            let mode = CGDisplayCopyDisplayMode(id)
            var display: [String: Any] = [
                "id": Int(id), "primary": id == CGMainDisplayID(),
                "x": bounds.minX, "y": bounds.minY,
                "width": bounds.width, "height": bounds.height,
                "pixel_width": mode?.pixelWidth ?? CGDisplayPixelsWide(id),
                "pixel_height": mode?.pixelHeight ?? CGDisplayPixelsHigh(id)
            ]
            if let screen = screensByID[id] {
                let frame = screen.frame
                let visible = screen.visibleFrame
                display["visible_x"] = bounds.minX + visible.minX - frame.minX
                display["visible_y"] = bounds.minY + frame.maxY - visible.maxY
                display["visible_width"] = visible.width
                display["visible_height"] = visible.height
            }
            return display
        }
    }

    if !follow { reference = nil }
    if follow && reference == nil { return emit("missing_reference") }

    if scope == "displays" {
        guard let displays = readDisplays() else { return emit("unsupported_metadata") }
        guard let current = readDisplays(),
              NSArray(array: displays).isEqual(to: current) else { return emit("stale_context") }
        return emit("success", ["displays": displays])
    }

    // Canonical system bundles with fixed disclosure labels in Python.
    let allowed = [
        "com.apple.calculator": "/System/Applications/Calculator.app",
        "com.apple.TextEdit": "/System/Applications/TextEdit.app",
        "com.apple.Terminal": "/System/Applications/Utilities/Terminal.app"
    ]
    guard let app = NSWorkspace.shared.frontmostApplication,
          let bundle = app.bundleIdentifier, app.processIdentifier > 0,
          let launched = app.launchDate else { return emit("unsupported_metadata") }
    guard let expected = allowed[bundle], app.bundleURL?.path == expected else {
        return emit("protected_application")
    }

    func sameForeground() -> Bool {
        guard let current = NSWorkspace.shared.frontmostApplication else { return false }
        return current.processIdentifier == app.processIdentifier &&
            current.bundleIdentifier == bundle && current.bundleURL?.path == expected &&
            current.launchDate == launched
    }

    let pid = app.processIdentifier
    if let previous = reference,
       previous.pid != pid || previous.bundle != bundle || previous.launched != launched {
        return emit("changed_reference")
    }
    var fields: [String: Any] = ["bundle": bundle, "pid": Int(pid)]
    if scope == "app" {
        guard sameForeground() else { return emit("stale_context") }
        reference = DesktopReference(pid: pid, bundle: bundle, launched: launched, window: nil)
        return emit("success", fields)
    }

    guard AXIsProcessTrusted() else { return emit("missing_permission") }
    let target = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(target, 0.7)

    func attribute(_ element: AXUIElement, _ name: String) -> (AXError, CFTypeRef?) {
        var value: CFTypeRef?
        let status = AXUIElementCopyAttributeValue(element, name as CFString, &value)
        return (status, value)
    }

    func windowElement(_ value: CFTypeRef?) -> AXUIElement? {
        guard let value = value, CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
        return (value as! AXUIElement)
    }

    func geometry(_ window: AXUIElement) -> CGRect? {
        let (positionStatus, position) = attribute(window, kAXPositionAttribute)
        let (sizeStatus, size) = attribute(window, kAXSizeAttribute)
        guard positionStatus == .success, sizeStatus == .success,
              let position = position, let size = size,
              CFGetTypeID(position) == AXValueGetTypeID(), CFGetTypeID(size) == AXValueGetTypeID() else {
            return nil
        }
        var origin = CGPoint.zero
        var dimensions = CGSize.zero
        guard AXValueGetValue(position as! AXValue, .cgPoint, &origin),
              AXValueGetValue(size as! AXValue, .cgSize, &dimensions),
              origin.x.isFinite, origin.y.isFinite, dimensions.width.isFinite, dimensions.height.isFinite,
              dimensions.width > 0, dimensions.height > 0 else { return nil }
        return CGRect(origin: origin, size: dimensions)
    }

    func state(_ window: AXUIElement, _ name: String) -> Bool? {
        let (status, value) = attribute(window, name)
        guard status == .success, let value = value, CFGetTypeID(value) == CFBooleanGetTypeID() else {
            return nil
        }
        return (value as? NSNumber)?.boolValue
    }

    let (focusStatus, focus) = attribute(target, kAXFocusedWindowAttribute)
    guard sameForeground() else { return emit("stale_context") }
    if focusStatus == .noValue { return emit("no_eligible_window") }
    if focusStatus == .attributeUnsupported { return emit("unsupported_metadata") }
    guard focusStatus == .success, let window = windowElement(focus) else {
        return emit("provider_failure")
    }
    var owner: pid_t = 0
    guard AXUIElementGetPid(window, &owner) == .success, owner == pid else {
        return emit("ambiguous_context")
    }
    if let previous = reference?.window {
        guard attribute(previous, kAXRoleAttribute).0 == .success, CFEqual(previous, window) else {
            return emit("changed_reference")
        }
    }
    guard let bounds = geometry(window) else {
        return emit(sameForeground() ? "unsupported_metadata" : "stale_context")
    }
    let fullscreen = scope == "associated" ? nil : state(window, "AXFullScreen")
    let minimized = scope == "associated" ? nil : state(window, kAXMinimizedAttribute)
    let displays = (scope == "associated" || scope == "context") ? readDisplays() : nil
    if scope == "associated" || scope == "context" {
        guard let first = displays else { return emit("unsupported_metadata") }
        guard let current = readDisplays(), NSArray(array: first).isEqual(to: current) else {
            return emit("stale_context")
        }
        fields["displays"] = first
    }
    let (updatedStatus, updatedFocus) = attribute(target, kAXFocusedWindowAttribute)
    guard updatedStatus == .success, let currentWindow = windowElement(updatedFocus),
          CFEqual(window, currentWindow), geometry(currentWindow) == bounds, sameForeground() else {
        return emit("stale_context")
    }
    if scope != "associated" {
        guard state(currentWindow, "AXFullScreen") == fullscreen,
              state(currentWindow, kAXMinimizedAttribute) == minimized, sameForeground() else {
            return emit("stale_context")
        }
    }
    var snapshot: [String: Any] = [
        "owner_pid": Int(owner), "x": bounds.minX, "y": bounds.minY,
        "width": bounds.width, "height": bounds.height
    ]
    snapshot["fullscreen"] = fullscreen
    snapshot["minimized"] = minimized
    fields["window"] = snapshot
    reference = DesktopReference(pid: pid, bundle: bundle, launched: launched, window: window)
    emit("success", fields)
}

let observationScopes = ["app", "window", "displays", "associated", "context"]
if CommandLine.arguments.count == 2 && CommandLine.arguments[1] == "--observe-session" {
    var reference: DesktopReference?
    // Wait only for requests. Drop the native handle and exit after one idle minute.
    var input = pollfd(fd: STDIN_FILENO, events: Int16(POLLIN), revents: 0)
    while poll(&input, 1, 60_000) > 0, let line = readLine() {
        let parts = line.split(separator: " ")
        guard parts.count == 3, (parts[0] == "anchor" || parts[0] == "follow"),
              observationScopes.contains(String(parts[1])), parts[2].count == 32,
              parts[2].utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else { break }
        observeDesktop(String(parts[1]), String(parts[2]), parts[0] == "follow", &reference)
    }
    exit(0)
}

if CommandLine.arguments.count == 4 && CommandLine.arguments[1] == "--observe" {
    let scope = CommandLine.arguments[2]
    if observationScopes.contains(scope) {
        var reference: DesktopReference?
        observeDesktop(scope, CommandLine.arguments[3], false, &reference)
    }
    exit(0)
}

struct WindowInfo: Codable {
    let window_id: Int
    let owner_name: String
    let owner_pid: Int
    let title: String
    let x: Double
    let y: Double
    let width: Double
    let height: Double
    let layer: Int
    let is_on_screen: Bool
    let display_index: Int
}

struct ScreenInfo: Codable {
    let index: Int
    let is_primary: Bool
    let width: Double
    let height: Double
    let visible_x: Double
    let visible_y: Double
    let visible_width: Double
    let visible_height: Double
}

struct CaptureDisplay: Codable, Equatable {
    let id: UInt32
    let index: Int
    let x: Double
    let y: Double
    let width: Double
    let height: Double
    let scale: Double
}

func captureDisplays() -> [CaptureDisplay]? {
    let screens = NSScreen.screens
    let displays = screens.enumerated().compactMap { index, screen -> CaptureDisplay? in
        guard let number = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber
        else { return nil }
        let id = number.uint32Value
        let bounds = CGDisplayBounds(id)
        guard id > 0, !bounds.isEmpty, screen.backingScaleFactor > 0 else { return nil }
        return CaptureDisplay(id: id, index: index + 1, x: bounds.minX, y: bounds.minY,
                              width: bounds.width, height: bounds.height, scale: screen.backingScaleFactor)
    }
    guard !displays.isEmpty, displays.count == screens.count,
          Set(displays.map { $0.id }).count == displays.count else { return nil }
    return displays
}

struct DesktopContext: Codable {
    let capture_inspection_version: Int?
    let capture_inspection_nonce: String?
    let capture_displays: [CaptureDisplay]?
    let status: String
    let frontmost_app_name: String
    let frontmost_bundle_id: String
    let frontmost_pid: Int
    let frontmost_bundle_path: String
    let active_window_title: String
    let active_window_bounds: [String: Double]
    let active_window_display: Int
    let is_fullscreen: Bool
    let is_minimized: Bool
    let screens: [ScreenInfo]
    let visible_windows: [WindowInfo]
    let timestamp_utc: String
}

let captureArgument = CommandLine.arguments.firstIndex(of: "--capture-inspection")
guard captureArgument != nil else { exit(0) }
let captureInspection = captureArgument != nil
let captureNonce = captureArgument.flatMap { index in
    CommandLine.arguments.dropFirst(index + 1).first
}
if captureInspection && captureNonce == nil {
    print("{\"status\":\"failed\"}")
    exit(0)
}
if captureInspection && !CGPreflightScreenCaptureAccess() {
    print("{\"status\":\"helper_permission_unavailable\"}")
    exit(0)
}

let reviewedDisplays = captureDisplays()

// 1. Screens Discovery
var screensList: [ScreenInfo] = []
for (idx, sc) in NSScreen.screens.enumerated() {
    screensList.append(ScreenInfo(
        index: idx,
        is_primary: (idx == 0),
        width: Double(sc.frame.width),
        height: Double(sc.frame.height),
        visible_x: Double(sc.visibleFrame.origin.x),
        visible_y: Double(sc.visibleFrame.origin.y),
        visible_width: Double(sc.visibleFrame.width),
        visible_height: Double(sc.visibleFrame.height)
    ))
}

func getDisplayIndex(x: Double, w: Double) -> Int {
    let midX = x + (w / 2.0)
    for (idx, sc) in NSScreen.screens.enumerated() {
        let f = sc.frame
        if midX >= Double(f.origin.x) && midX <= Double(f.origin.x + f.width) {
            return idx
        }
    }
    return 0
}

// 2. Frontmost Application
let frontApp = NSWorkspace.shared.frontmostApplication
let frontName = frontApp?.localizedName ?? "Unknown"
let frontBundle = frontApp?.bundleIdentifier ?? "Unknown"
let frontPid = Int(frontApp?.processIdentifier ?? 0)

var winList: [WindowInfo] = []
var activeWinTitle = ""
var activeWinBounds: [String: Double] = ["x": 0, "y": 0, "width": 0, "height": 0]
var activeWinDisplay = 0
var isFullscreen = false
var isMinimized = false
var selectedCaptureWindow = false
var captureMetadataComplete = true

// 3. Quartz Window List Inspection
if let rawList = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] {
    for raw in rawList {
        let winId = raw[kCGWindowNumber as String] as? Int ?? 0
        let owner = raw[kCGWindowOwnerName as String] as? String ?? ""
        let pid = raw[kCGWindowOwnerPID as String] as? Int ?? 0
        let title = raw[kCGWindowName as String] as? String ?? ""
        let layer = raw[kCGWindowLayer as String] as? Int ?? 0
        let onScreen = raw[kCGWindowIsOnscreen as String] as? Bool
        if captureInspection && pid == frontPid &&
            (raw[kCGWindowLayer as String] == nil || raw[kCGWindowBounds as String] == nil) {
            captureMetadataComplete = false
        }

        var x = 0.0, y = 0.0, w = 0.0, h = 0.0
        if let bDict = raw[kCGWindowBounds as String] as? [String: Any] {
            x = (bDict["X"] as? NSNumber)?.doubleValue ?? 0.0
            y = (bDict["Y"] as? NSNumber)?.doubleValue ?? 0.0
            w = (bDict["Width"] as? NSNumber)?.doubleValue ?? 0.0
            h = (bDict["Height"] as? NSNumber)?.doubleValue ?? 0.0
        }

        // Layer 0 corresponds to normal application windows
        if layer == 0 && w > 10 && h > 10 {
            // Capture uses a Quartz window ID, independent of the AppKit display heuristic.
            let dispIdx = captureInspection ? 0 : getDisplayIndex(x: x, w: w)
            let winObj = WindowInfo(
                window_id: winId,
                owner_name: owner,
                owner_pid: pid,
                title: title,
                x: x,
                y: y,
                width: w,
                height: h,
                layer: layer,
                is_on_screen: onScreen ?? !captureInspection,
                display_index: dispIdx
            )
            winList.append(winObj)

            if captureInspection ? (pid == frontPid && !selectedCaptureWindow) : (owner == frontName && activeWinTitle.isEmpty) {
                selectedCaptureWindow = captureInspection
                activeWinTitle = title
                activeWinBounds = ["x": x, "y": y, "width": w, "height": h]
                activeWinDisplay = dispIdx

                // Detect fullscreen if window dimensions match primary or target screen
                if !captureInspection && NSScreen.screens.contains(where: {
                    abs(Double($0.frame.width) - w) < 2.0 && abs(Double($0.frame.height) - h) < 2.0
                }) {
                    isFullscreen = true
                }
            }
        }
    }
} else if captureInspection {
    captureMetadataComplete = false
}

// Reject a foreground change across the Quartz query. The two APIs do not
// provide a single atomic snapshot.
if captureInspection {
    let current = NSWorkspace.shared.frontmostApplication
    if current?.processIdentifier != frontApp?.processIdentifier ||
        current?.bundleIdentifier != frontApp?.bundleIdentifier ||
        current?.bundleURL != frontApp?.bundleURL {
        print("{\"status\":\"foreground_changed\"}")
        exit(0)
    }
}

let formatter = ISO8601DateFormatter()
let timestamp = formatter.string(from: Date())

let ctx = DesktopContext(
    capture_inspection_version: captureInspection ? 3 : nil,
    capture_inspection_nonce: captureNonce,
    capture_displays: reviewedDisplays,
    status: captureMetadataComplete && reviewedDisplays != nil && reviewedDisplays == captureDisplays() ? "success" : "failed",
    frontmost_app_name: frontName,
    frontmost_bundle_id: frontBundle,
    frontmost_pid: frontPid,
    frontmost_bundle_path: frontApp?.bundleURL?.path ?? "",
    active_window_title: activeWinTitle,
    active_window_bounds: activeWinBounds,
    active_window_display: activeWinDisplay,
    is_fullscreen: isFullscreen,
    is_minimized: isMinimized,
    screens: screensList,
    visible_windows: winList,
    timestamp_utc: timestamp
)

let encoder = JSONEncoder()
encoder.outputFormatting = .prettyPrinted
if let data = try? encoder.encode(ctx), let out = String(data: data, encoding: .utf8) {
    print(out)
}
