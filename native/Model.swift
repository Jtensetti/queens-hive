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
    let gap, rowgap: String
}

struct PageLink: Decodable {
    let label, url: String
}

struct Run: Decodable {
    var node: Int? = nil
    var canvasColor: String? = nil
    var background: String? = nil
    var backgroundEnd: Bool? = nil
    var linkBox: String? = nil
    var marginTop: CGFloat? = nil
    var controlLabel: String? = nil
    var submitTarget: Int? = nil
    let videoURL: String?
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

struct Control: Decodable {
    let kind, name, autocomplete, placeholder: String
    let form: Int
    let login: Bool
}

struct SiteCookie: Codable {
    let site, path, name, value, same: String
    let expires: Double
    let deleted: Bool
}

struct Page: Decodable {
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

    var refusal: String? {
        accessNotice ?? (verificationPrompt ? "Webbplatsen kräver verifiering." : nil)
    }

    let scrollIndex: Int?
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
    let follow: String?
    let continuation: String?
    let interactive: Bool
    let javascript: String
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
    var history = ["hive:home"]
    var index = 0
    var requestAddress: String { history[index] }
    // The displayed document always owns its real origin. A redirected
    // verification URL belongs to that document alone, never to a retry.
    private var redirectedSearchIndex: Int?
    var address: String {
        if redirectedSearchIndex == index, let page { return page.address }
        return requestAddress
    }
    var layoutWidth = 0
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

    func accept(_ response: Page, isSearch: Bool) {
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
    var y: CGFloat = 0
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

    func visit(_ address: String, replacing: Bool = false) {
        redirectedSearchIndex = nil
        if !refusals.isEmpty && (replacing || requestAddress != address) {
            let last = replacing ? index - 1 : index
            refusals = refusals.filter { $0.key <= last }
        }
        if replacing {
            history.removeSubrange((index + 1)..<history.endIndex)
            history[index] = address
        } else if requestAddress != address {
            history.removeSubrange((index + 1)..<history.endIndex)
            history.append(address)
            index += 1
        }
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
}
