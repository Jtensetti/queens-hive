import Foundation

/// Newline-delimited UTF-8 messages from the document process. Scan each
/// incoming chunk once. A pending frame can span thousands of pipe reads.
struct PageFrames {
    private let limit: Int
    private var pending = Data()

    init(limit: Int = 32 * 1024 * 1024) { self.limit = limit }

    mutating func append(_ chunk: Data) -> [Data]? {
        var frames: [Data] = []
        var start = chunk.startIndex
        while start < chunk.endIndex {
            let end = chunk[start...].firstIndex(of: 10) ?? chunk.endIndex
            guard end - start <= limit - pending.count else { return nil }
            pending.append(chunk[start..<end])
            if end == chunk.endIndex { break }
            frames.append(pending)
            pending = Data()
            start = end + 1
        }
        return frames
    }
}

struct Track: Decodable, Equatable {
    let owner, child, row, column, cols, offset, weight, units: Int
    let beforePixels, pixels, totalPixels: Int
    let beforePercent, percent, totalPercent: Int
    let minimumPixels: Int?
    let gap, rowgap: String
}

struct PageLink: Decodable {
    let label, url: String
}

struct Run: Decodable {
    var canShowImageLink: Bool {
        kind == "image" && visual == nil && href.hasPrefix("https://")
    }

    // A final bitmap can fail both in transit and at native decode time.
    // Keep an otherwise unnamed link reachable without duplicating its caption.
    static func missingImageLinks(_ runs: [Run], decoded: (String) -> Bool) -> Set<Int> {
        // Scripted elements may share a URL but dispatch to different nodes.
        struct Action: Hashable { let href: String; let target: Int }
        var named = Set<Action>(), missing = [Action:Int]()
        for (i, run) in runs.enumerated() where !run.href.isEmpty {
            guard run.kind == "image" || run.kind == "text" else { continue }
            let action = Action(href:run.href, target:run.target)
            if !run.data.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty ||
               (run.kind == "image" && decoded(run.image)) {
                named.insert(action)
            } else if run.canShowImageLink, missing[action] == nil {
                missing[action] = i
            }
        }
        return Set(missing.compactMap { named.contains($0.key) ? nil : $0.value })
    }

    var node: Int? = nil
    var frame: String? = nil
    var canvasColor: String? = nil
    var background: String? = nil
    var backgroundEnd: Bool? = nil
    var linkBox: String? = nil
    var mediaWidth: String? = nil
    var mediaHeight: String? = nil
    var inlineImage: Bool? = nil
    var mediaAspect: String? = nil
    var marginTop: CGFloat? = nil
    var controlLabel: String? = nil
    var submitTarget: Int? = nil
    let videoURL: String?
    var videoMuted: Bool? = nil
    var audioURL: String? = nil
    var audioMuted: Bool? = nil
    let banner: Int?
    let visual, accent: String?
    let menu: [PageLink]?
    let target: Int
    let textLines: Int?
    let medium: Bool?
    let tracks: [Track]
    let kind, data, href, color, size, anchor, align, family, image: String
    let indent: Int
    let bold, italic, mono, pre: Bool
}

struct ChildFrame: Decodable {
    let width, height: Int
    let runs: [Run]
    let images: [String:String]
}

struct Control: Decodable {
    let kind, name, autocomplete, placeholder: String
    let form: Int
    let login: Bool
    let implicitSearch: Bool?
}

struct SiteCookie: Codable {
    let site, path, name, value, same: String
    let expires: Double
    let deleted: Bool
}

struct WebStorage: Decodable {
    let site: String
    let local, session: [[String]]

    static func valid(_ rows: [[String]]) -> Bool {
        guard rows.count <= 128 else { return false }
        var remaining = 16384
        // Swift String equality folds canonically equivalent keys. JS does not.
        var keys = Set<Data>()
        for row in rows {
            guard row.count == 2 else { return false }
            remaining -= row[0].utf16.count + row[1].utf16.count
            guard remaining >= 0, keys.insert(Data(row[0].utf8)).inserted else { return false }
        }
        return true
    }
}

struct SiteSearch: Equatable {
    let domain: String
    private let template: String
    private static let slot = "{searchTerms}"

    private static func authority(_ text: String) -> String? {
        guard text.utf8.count <= 8192, text.hasPrefix("https://"),
              text.rangeOfCharacter(from:.controlCharacters) == nil,
              !text.contains("\\"), let url = URLComponents(string:text),
              url.user == nil, url.password == nil, let host = url.host, !host.isEmpty,
              host.utf8.allSatisfy({ (48...57).contains($0) || (65...90).contains($0) ||
                  (97...122).contains($0) || $0 == 45 || $0 == 46 }),
              (1...65535).contains(url.port ?? 443) else { return nil }
        let raw = text.dropFirst(8).prefix { !"/?#".contains($0) }
        let port = url.port.map { ":\($0)" } ?? ""
        guard raw.lowercased() == (host + port).lowercased() else { return nil }
        return host.lowercased() + (url.port == 443 ? "" : port)
    }

    init?(page: String, template: String) {
        guard let domain = Self.authority(page), template.utf8.count <= 2048,
              template.utf8.allSatisfy({ (33...126).contains($0) }), !template.contains("#"),
              template.components(separatedBy:Self.slot).count == 2,
              let split = template.firstIndex(of:"?") else { return nil }
        var names = Set<String>(), found = false
        for field in template[split...].dropFirst().split(separator:"&") {
            let pair = field.split(separator:"=",maxSplits:1,omittingEmptySubsequences:false)
            guard pair.count == 2, let key = String(pair[0]).removingPercentEncoding,
                  !key.isEmpty, names.insert(key).inserted else { return nil }
            if pair[1] == Self.slot { found = true }
        }
        let sample = template.replacingOccurrences(of:Self.slot,with:"test")
        guard found, !sample.contains("{"), !sample.contains("}"),
              let decoded = sample.removingPercentEncoding, decoded.rangeOfCharacter(from:.controlCharacters) == nil,
              Self.authority(sample) == domain else { return nil }
        self.domain = domain
        self.template = template
    }

    func address(for input: String) -> String? {
        guard input.utf8.count <= 8192, input.rangeOfCharacter(from:.controlCharacters) == nil else { return nil }
        let value = input.trimmingCharacters(in:.whitespacesAndNewlines)
        let safe = CharacterSet(charactersIn:"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
        guard !value.isEmpty, let query = value.addingPercentEncoding(withAllowedCharacters:safe) else { return nil }
        let result = template.replacingOccurrences(of:Self.slot,with:query)
        return Self.authority(result) == domain ? result : nil
    }
}

struct StyleResources: Decodable {
    let initial, ready, admitted, loaded, failed: Int
}

struct StyleProjection: Decodable {
    let source_rules, emitted_rules, emitted_declarations: Int
}

struct MediaTarget: Equatable {
    let node: Int
    let url: String
    let audioOnly: Bool

    var urlKey: String { audioOnly ? "audioURL" : "videoURL" }

    func source(in run: Run) -> String? {
        guard run.node == node, (run.audioURL == nil) != (run.videoURL == nil) else { return nil }
        return audioOnly ? run.audioURL : run.videoURL
    }

    func matches(_ run: Run) -> Bool { source(in:run) == url }
}

struct BufferedVideo: Decodable {
    let node: Int
    let videoURL: String
    let data: Data

    func matches(_ target: MediaTarget, site: String) -> Bool {
        guard !target.audioOnly, node > 0, target.node == node, target.url == videoURL,
              site.hasPrefix("https://"), videoURL.utf8.count <= 8192,
              let suffix = videoURL.split(separator:"-").last, let id = Int(suffix),
              (1...64).contains(id), videoURL == "blob:\(site)/qh-mse-\(id)",
              (16...524_288).contains(data.count) else { return false }
        return data.dropFirst(4).prefix(4).elementsEqual("ftyp".utf8)
    }
}

struct MediaAction: Decodable {
    let id, node: Int
    let operation: String
    let audioURL, videoURL: String?
    let currentTime: Double?

    var target: MediaTarget? {
        guard (audioURL == nil) != (videoURL == nil), let url = audioURL ?? videoURL else { return nil }
        return MediaTarget(node:node,url:url,audioOnly:audioURL != nil)
    }
}

struct Page: Decodable {
    var webStorage, submittedStorage: WebStorage?
    let httpStatus: Int?
    var verificationPrompt: Bool {
        // A search or an article about CAPTCHA can mention it in the title.
        // For a normal 200 response require a challenge title or corroborating text.
        let heading = title.lowercased().split(whereSeparator: { $0.isWhitespace }).joined(separator:" ")
        if ["captcha", "recaptcha", "hcaptcha", "captcha verification", "captcha required"].contains(heading) {
            return true
        }
        let prompts = ["verify you are human", "please verify you are human", "verify that you are human",
                       "verifiera att du är människa", "verifiera att du är en människa",
                       "bekräfta att du är människa", "bekräfta att du är en människa"]
        if (httpStatus == 200 || httpStatus == 202) && prompts.contains(heading) { return true }
        if httpStatus == 202 && heading.contains("captcha") { return true }
        guard httpStatus == 202 || (httpStatus == 200 && heading.contains("captcha")) else { return false }
        let phrases = ["verify you are human", "made by a human", "verify that you are",
                       "verifiera att du är", "bekräfta att du är"]
        // Preserve inline word boundaries across emphasis and other spans.
        // Never assemble a challenge from unrelated blocks or search links.
        let groups = runs.prefix(80).split(whereSeparator: { $0.kind != "text" || !$0.href.isEmpty })
        return groups.contains { group in
            let text = group.map { $0.data }.joined().split(whereSeparator: { $0.isWhitespace }).joined(separator:" ")
            return phrases.contains(where: { text.localizedCaseInsensitiveContains($0) })
        }
    }

    var accessNotice: String? {
        switch httpStatus {
        case 403: return "Webbplatsen nekade åtkomst."
        case 429: return "För många förfrågningar. Vänta innan du försöker igen."
        default: return nil
        }
    }

    var scriptSizeNotice: String? {
        guard httpStatus == 200, provisional != true, refusal == nil, javascript != "blocked-profile" else { return nil }
        switch scriptSizeLimit {
        case "file": return "Ett skript var större än Queen’s Hive tillåter."
        case "total": return "Sidans skript överskred den sammanlagda storleksgränsen."
        case "both": return "Sidan överskred gränsen både för ett enskilt skript och för skripten tillsammans."
        default: return nil
        }
    }

    var siteSearch: SiteSearch? {
        guard let template = siteSearchTemplate, scriptSizeNotice != nil,
              emptyNotice != nil else { return nil }
        return SiteSearch(page:address,template:template)
    }

    var emptyNotice: String? {
        guard provisional != true, (frames?.isEmpty ?? true), !runs.contains(where: { run in
            if run.kind == "input" || run.kind == "toggle" { return true }
            if run.node != nil && (run.videoURL?.isEmpty == false || run.audioURL?.isEmpty == false) { return true }
            if run.kind == "image" && (!run.image.isEmpty || run.canShowImageLink) { return true }
            return (run.kind == "text" || run.kind == "image") &&
                !run.data.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty
        }) else { return nil }
        if let refusal { return refusal }
        if let scriptSizeNotice { return scriptSizeNotice }
        if httpStatus == 200 && javascript == "blocked-csp" {
            return "Queen’s Hive kunde inte köra skripten med sidans säkerhetsregler."
        }
        if httpStatus == 200 && javascript == "active" && scriptErrors > 0 {
            return "Ett skript på sidan misslyckades. Du kan försöka igen med ⌘R."
        }
        return "Queen’s Hive hittade inget innehåll att visa. Du kan försöka igen med ⌘R."
    }

    var refusal: String? {
        accessNotice ?? (verificationPrompt ? "Webbplatsen kräver verifiering." : nil)
    }

    let scrollIndex: Int?
    let scrollY: Double?
    let documentIndex, documentLength, documentRevision: Int?
    // Only the live document owns its entries and JS state. No list of
    // URLs or serialized state is transferred to the browser process.
    var documentHistory: (index: Int, length: Int)? {
        guard let index = documentIndex, let length = documentLength,
              (2...32).contains(length), (0..<length).contains(index),
              provisional != true, interactive, javascript == "active",
              address.hasPrefix("https://"), refusal == nil else { return nil }
        return (index, length)
    }
    let provisional: Bool?
    let pendingSearchTargets: [Int]?
    let responsive: Bool?
    let controls: [String:Control]
    let cookies: [SiteCookie]
    let submitTargets: [String:Int]?
    let notice: String?
    let navigated: Bool?
    let address, title, security: String
    let runs: [Run]
    let images: [String:String]
    let frames: [String:ChildFrame]?
    let follow: String?
    let continuation: String?
    let interactive: Bool
    let javascript: String
    let mediaAction: MediaAction?
    let mediaSource: BufferedVideo?
    let styleResources: StyleResources?
    let styleProjection: StyleProjection?
    let scriptSizeLimit: String?
    let siteSearchTemplate: String?
    let scriptErrors: Int
}

enum Policy: String, CaseIterable {
    case strict, hybrid, compatible
    var name: String {
        switch self {
        case .strict: return "Strikt · ML-KEM-1024"
        case .hybrid: return "Hybrid · ML-KEM-1024 eller 768"
        case .compatible: return "Kompatibelt · klassiskt tillåtet"
        }
    }
}

final class Tab {
    enum HistoryStep { case traverse, load }

    private(set) var history = ["hive:home"]
    private var offsets: [CGFloat] = [0]
    private struct ImageViewport {
        let indices: [Int]
        let link: Int
        let top: CGFloat
    }
    private var imageViews: [Int:ImageViewport] = [:]
    var imageFocus: [Int]? { imageViews[index]?.indices }

    func rememberImages(_ boxes: [Int:CGRect], in viewport: CGRect) {
        imageViews[index] = nil
        guard viewport.minY > 0, !boxes.isEmpty, let page, page.provisional != true,
              page.httpStatus == 200, page.address == requestAddress, page.refusal == nil else { return }
        let visible = boxes.filter { $0.value.intersects(viewport) && page.runs.indices.contains($0.key) }
            .sorted { a,b in a.value.minY == b.value.minY ? a.key < b.key : a.value.minY < b.value.minY }
        guard let first = visible.first else { return }
        // Only positions cross the process boundary. The link hash stays in this tab.
        if imageViews.count >= 32, let oldest = imageViews.keys.min() { imageViews[oldest] = nil }
        imageViews[index] = ImageViewport(indices:visible.prefix(20).map { $0.key },
            link:page.runs[first.key].href.hashValue, top:(first.value.minY - viewport.minY) / zoom)
    }

    func restoreImages(_ boxes: [Int:CGRect]) {
        guard let view = imageViews[index], let i = view.indices.first, let box = boxes[i],
              let page, page.provisional != true, page.refusal == nil, page.httpStatus == 200,
              page.scrollIndex == nil, page.scrollY == nil, page.runs.indices.contains(i),
              page.runs[i].href.hashValue == view.link else { return }
        y = box.minY - view.top * zoom
    }
    // Remember the action, never a second copy of the query.
    private var siteSearchEntries = IndexSet()
    var siteSearchStopped: Bool {
        guard siteSearchEntries.contains(index), !loading, error == nil, let page,
              page.address == address, page.httpStatus == 200, page.refusal == nil else { return false }
        return page.emptyNotice != nil
    }
    var index = 0
    var requestAddress: String { history[index] }
    // The displayed document always owns its real origin. A redirected
    // verification URL belongs to that document alone, never to a retry.
    private var redirectedSearchIndex: Int?
    var address: String {
        if redirectedSearchIndex == index, let page { return page.address }
        return requestAddress
    }
    var layoutWidth = 0, layoutHeight = 0
    // Keep only a fixed message per refused history entry. Do not retain
    // document frames, cookies, verification tokens or form edits here.
    private var refusals: [Int:String] = [:]
    var page: Page? {
        didSet {
            if page == nil { redirectedSearchIndex = nil }
            if let page, page.provisional != true, page.address == address {
                refusals[index] = page.refusal
            }
        }
    }

    func historyStep(_ delta: Int) -> HistoryStep? {
        guard delta == -1 || delta == 1 else { return nil }
        if let page, page.address == requestAddress, error == nil,
           let local = page.documentHistory {
            // Wait for the committed position before interpreting a second
            // shortcut. A missing pipe must never turn a local step into a GET.
            guard !waiting else { return nil }
            if (0..<local.length).contains(local.index + delta) {
                return input == nil ? nil : .traverse
            }
        }
        return history.indices.contains(index + delta) ? .load : nil
    }

    func accept(_ response: Page, isSearch: Bool) {
        if response.address != requestAddress { imageViews[index] = nil }
        // A push in an already displayed document starts a new branch.
        // Loading a document from Back can also push during startup. Keep
        // the external Forward destination in that case and on traversals.
        if index + 1 < history.count, let previous = page, previous.provisional != true,
           previous.address == requestAddress, response.navigated != true,
           response.documentHistory != nil, let revision = response.documentRevision,
           revision > (previous.documentRevision ?? 0) {
            pruneForward()
            refusals = refusals.filter { $0.key <= index }
        }
        // Wait for the final frame before committing a search redirect.
        // A successful redirect or a new document still gets its own URL.
        if isSearch && response.navigated != true &&
            (response.provisional == true || response.refusal != nil) {
            redirectedSearchIndex = index
        } else {
            redirectedSearchIndex = nil
            history[index] = response.address
        }
        page = response
    }

    func beginLoad(restoring: Bool) -> Bool {
        stop()
        edits.removeAll()
        page = nil
        error = nil
        if restoring, let message = refusals[index] {
            error = message + " Tryck ⌘R om du vill försöka igen."
            return false
        }
        refusals[index] = nil
        loading = true
        return true
    }
    var error: String? { didSet { canChooseConnection = false; errorDetail = nil } }
    private(set) var errorDetail: String?
    private(set) var canChooseConnection = false
    func recordFailure(_ message: String, description: String) {
        error = description
        errorDetail = String(message.prefix(300))
        canChooseConnection = mode != .compatible && !message.contains("CERTIFICATE_VERIFY_FAILED") &&
            (message.contains("ALERT_HANDSHAKE_FAILURE") || message.contains("outside the active policy"))
    }
    var mode: Policy = .strict
    var zoom: CGFloat = 1
    var y: CGFloat {
        get { offsets[index] * zoom }
        set { offsets[index] = max(0, newValue / zoom) }
    }
    var sequence = 0
    var loading = false
    var task: Process?
    var input: FileHandle?
    var pendingLogin: (site:String, username:String, password:String)?
    var initiator = ""
    var edits: [Int:String] = [:]
    var request = 0
    var waiting = false
    var pendingClick: Int?
    var title: String { page?.title ?? (URL(string: address)?.host ?? "Ny flik") }

    private func pruneForward() {
        let forward = (index + 1)..<history.endIndex
        imageViews = imageViews.filter { $0.key <= index }
        siteSearchEntries.remove(integersIn:forward)
        offsets.removeSubrange(forward)
        history.removeSubrange(forward)
    }

    func visit(_ address: String, replacing: Bool = false, siteSearch: Bool = false) {
        redirectedSearchIndex = nil
        if !refusals.isEmpty && (replacing || siteSearch || requestAddress != address) {
            let last = replacing ? index - 1 : index
            refusals = refusals.filter { $0.key <= last }
        }
        if replacing {
            pruneForward()
            history[index] = address
        } else if siteSearch || requestAddress != address {
            pruneForward()
            history.append(address)
            offsets.append(0)
            index += 1
        }
        if siteSearch { siteSearchEntries.insert(index) }
        else { siteSearchEntries.remove(index) }
        imageViews[index] = nil
        y = 0
    }

    func stop() {
        pendingClick = nil
        pendingLogin = nil
        sequence += 1
        try? input?.close()
        input = nil
        waiting = false
        if let task, task.isRunning { task.terminate() }
        task = nil
        loading = false
    }

    // Both stores are deliberately ephemeral and confined to this open tab.
    private var origins: [WebStorage] = []

    func storageSeed(for site: String, blocked: Bool) -> [String:Any]? {
        guard !blocked, site.hasPrefix("https://"),
              let index = origins.firstIndex(where: { $0.site.utf8.elementsEqual(site.utf8) }) else { return nil }
        let stored = origins.remove(at:index)
        origins.append(stored)
        return ["site":stored.site, "local":stored.local, "session":stored.session]
    }

    func acceptStorage(from page: inout Page, site: String?, submittedSite: String? = nil, blocked: Bool) {
        defer { page.submittedStorage = nil; page.webStorage = nil }
        guard !blocked, page.provisional != true else { return }
        // Only the outgoing document can authorize a submit listener’s write.
        // Apply the destination last in case its script changed the same key.
        if page.navigated == true, let previous = self.page, let delta = page.submittedStorage {
            store(delta, from:previous, site:submittedSite)
        }
        if let delta = page.webStorage { store(delta, from:page, site:site) }
    }

    private func store(_ incoming: WebStorage, from page: Page, site: String?) {
        guard page.provisional != true, page.javascript == "active",
              page.httpStatus == 200, page.accessNotice == nil, !page.verificationPrompt,
              let site, site.hasPrefix("https://"), site.utf8.count <= 8192,
              incoming.site.utf8.elementsEqual(site.utf8),
              WebStorage.valid(incoming.local), WebStorage.valid(incoming.session) else { return }
        origins.removeAll { $0.site.utf8.elementsEqual(site.utf8) }
        if incoming.local.isEmpty && incoming.session.isEmpty { return }
        if origins.count == 16 { origins.removeFirst() }
        origins.append(incoming)
    }

    func discardSession() {
        stop()
        edits.removeAll()
        page = nil
        origins.removeAll()
        imageViews.removeAll()
    }
}
