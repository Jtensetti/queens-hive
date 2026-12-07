import Foundation

struct Run: Decodable {
    let kind, data, href, color, size, anchor, align, family, image: String
    let indent: Int
    let bold, italic, mono, pre: Bool
}

struct Page: Decodable {
    let address, title, security: String
    let runs: [Run]
    let images: [String:String]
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
    var address: String { history[index] }
    var page: Page?
    var error: String?
    var mode: Policy = .strict
    var zoom: CGFloat = 1
    var y: CGFloat = 0
    var sequence = 0
    var loading = false
    var task: Process?
    var title: String { page?.title ?? (URL(string: address)?.host ?? "Ny flik") }

    func visit(_ address: String) {
        if self.address != address {
            history.removeSubrange((index + 1)..<history.endIndex)
            history.append(address)
            index += 1
        }
        y = 0
    }

    func stop() {
        sequence += 1
        if let task, task.isRunning { task.terminate() }
        task = nil
        loading = false
    }
}
