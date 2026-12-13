import AppKit
import LocalAuthentication
import Security

let hiveMark = Bundle.main.url(forResource:"HiveMark", withExtension:"png").flatMap { NSImage(contentsOf:$0) }

func workspaceAlert() -> NSAlert {
    let alert = NSAlert()
    if let hiveMark { alert.icon = hiveMark }
    return alert
}

struct SiteTools: Codable {
    var css = ""
    var js = ""
}

enum SearchProvider: String, CaseIterable {
    case mojeek = "Mojeek"
    case qwant = "Qwant"
    case duckDuckGo = "DuckDuckGo"
    case google = "Google"

    private var endpoint: String {
        switch self {
        case .mojeek: return "https://www.mojeek.com/search?q="
        case .qwant: return "https://www.qwant.com/?q="
        case .duckDuckGo: return "https://html.duckduckgo.com/html/?q="
        case .google: return "https://www.google.com/search?q="
        }
    }

    func address(for query: String) -> String? {
        guard !query.isEmpty, query.utf8.count <= 8192,
              let encoded = query.addingPercentEncoding(withAllowedCharacters:.alphanumerics) else { return nil }
        let address = endpoint + encoded
        return address.utf8.count <= 8192 ? address : nil
    }

    // Only recover a query from the exact URL format produced here. Never forward a
    // redirected URL or any provider-specific tracking parameters to another service.
    static func originalQuery(_ address: String) -> String? {
        guard let provider = allCases.first(where: { address.hasPrefix($0.endpoint) }),
              let query = String(address.dropFirst(provider.endpoint.count)).removingPercentEncoding,
              provider.address(for:query) == address else { return nil }
        return query
    }
}

struct Workspace: Codable {
    let id: String
    var name: String
    var pinned = false
    var compactTabs: Bool?
    var blockJS: Bool?
    var defaultPolicy: String?
    private(set) var searchProviderName: String?
    var searchProvider: SearchProvider {
        get { SearchProvider(rawValue:searchProviderName ?? "") ?? .mojeek }
        set { searchProviderName = newValue.rawValue }
    }
    var accent = "Bärnsten"
    var tools: [String:SiteTools] = [:]
    var savedSites: [String]? = []
    static let guest = Workspace(id: "guest", name: "Gäst")
    var tint: NSColor {
        switch accent {
        case "Korall": return NSColor(srgbRed: 1, green: 0.60, blue: 0.53, alpha: 1)
        case "Lagun": return NSColor(srgbRed: 0.48, green: 0.84, blue: 0.84, alpha: 1)
        case "Salvia": return NSColor(srgbRed: 0.63, green: 0.84, blue: 0.69, alpha: 1)
        case "Iris": return NSColor(srgbRed: 0.78, green: 0.72, blue: 0.99, alpha: 1)
        default: return NSColor(srgbRed: 1, green: 0.77, blue: 0.40, alpha: 1)
        }
    }
}

final class Workspaces {
    private let defaults: UserDefaults
    private(set) var profiles: [Workspace]
    private(set) var id = "guest"
    var active: Workspace { profiles.first { $0.id == id } ?? .guest }

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        profiles = defaults.data(forKey: "workspaces.v1").flatMap { try? JSONDecoder().decode([Workspace].self, from: $0) } ?? [.guest]
        if !profiles.contains(where: { $0.id == "guest" }) { profiles.insert(.guest, at: 0) }
    }
    func select(_ profile: Workspace) {
        id = profile.id
        update(profile)
    }
    func update(_ profile: Workspace) {
        if let i = profiles.firstIndex(where: { $0.id == profile.id }) { profiles[i] = profile }
        else { profiles.append(profile) }
        if let data = try? JSONEncoder().encode(profiles) { defaults.set(data, forKey: "workspaces.v1") }
    }
    static func site(_ value: String) -> String? {
        if ["hive:home","hive:keys","hive:engine"].contains(value) { return value }
        guard let u = URLComponents(string:value), u.scheme?.lowercased() == "https",
              let host = u.url?.host?.lowercased(), !host.isEmpty, u.user == nil, u.password == nil else { return nil }
        return "https://" + host + ((u.port ?? 443) == 443 ? "" : ":" + String(u.port!))
    }
    static func authenticate(_ name: String, done: @escaping (Bool) -> Void) {
        let context = LAContext()
        context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "Öppna profilen " + name + " i Queen’s Hive") { success, _ in
            DispatchQueue.main.async { done(success) }
        }
    }
}

struct Vault {
    let profile: String
    let site: String

    private var query: [String:Any] {
        [kSecClass as String:kSecClassGenericPassword,
         kSecAttrService as String:"io.tensetti.queens-hive.login." + profile + "." + site]
    }
    private func checked(_ status: OSStatus) throws {
        if status != errSecSuccess {
            throw NSError(domain:NSOSStatusErrorDomain,code:Int(status),
                          userInfo:[NSLocalizedDescriptionKey:SecCopyErrorMessageString(status,nil) as String? ?? "Nyckelringen är otillgänglig."])
        }
    }
    func accounts() throws -> [String] {
        var q = query
        q[kSecMatchLimit as String] = kSecMatchLimitAll
        q[kSecReturnAttributes as String] = true
        var item: CFTypeRef?
        let status = SecItemCopyMatching(q as CFDictionary,&item)
        if status == errSecItemNotFound { return [] }
        try checked(status)
        return (item as? [[String:Any]] ?? []).compactMap { $0[kSecAttrAccount as String] as? String }.sorted()
    }
    func read(_ account: String) throws -> String {
        var q = query
        q[kSecAttrAccount as String] = account
        q[kSecReturnData as String] = true
        var item: CFTypeRef?
        try checked(SecItemCopyMatching(q as CFDictionary,&item))
        guard let bytes = item as? Data, let value = String(data:bytes,encoding:.utf8) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return value
    }
    func save(_ account: String, _ password: String) throws {
        var q = query
        q[kSecAttrAccount as String] = account
        let value = [kSecValueData as String:Data(password.utf8)]
        let result = SecItemUpdate(q as CFDictionary,value as CFDictionary)
        if result == errSecItemNotFound {
            q[kSecAttrLabel as String] = "Queen’s Hive · " + site
            q.merge(value) { _,new in new }
            try checked(SecItemAdd(q as CFDictionary,nil))
        } else { try checked(result) }
    }
    func remove(_ account: String) throws {
        var q = query
        q[kSecAttrAccount as String] = account
        try checked(SecItemDelete(q as CFDictionary))
    }
}

final class EdgeMark: NSView {
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

final class ChromeRoot: NSView {
    var move: (CGPoint?) -> Void = { _ in }
    private var area: NSTrackingArea?
    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let area { removeTrackingArea(area) }
        let current = NSTrackingArea(rect:.zero, options:[.activeInKeyWindow,.inVisibleRect,.mouseEnteredAndExited,.mouseMoved],owner:self,userInfo:nil)
        addTrackingArea(current); area = current
    }
    override func mouseMoved(with event: NSEvent) { move(convert(event.locationInWindow,from:nil)) }
    // AppKit sends entry events when it rebuilds tracking areas under a stationary
    // pointer. Only real movement should reopen controls after navigation.
    override func mouseExited(with event: NSEvent) { move(nil) }
}

func editor(_ text: String) -> (NSScrollView,NSTextView) {
    let scroll = NSTextView.scrollableTextView()
    let view = scroll.documentView as! NSTextView
    view.isRichText = false
    view.isAutomaticQuoteSubstitutionEnabled = false
    view.isAutomaticDashSubstitutionEnabled = false
    view.isAutomaticTextReplacementEnabled = false
    view.font = .monospacedSystemFont(ofSize:13,weight:.regular)
    view.textContainerInset = NSSize(width:8,height:8)
    view.string = text
    scroll.hasVerticalScroller = true; scroll.autohidesScrollers = true
    scroll.borderType = .bezelBorder
    return (scroll,view)
}
