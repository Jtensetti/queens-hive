import Foundation

struct Choice: Decodable {
    let action, label, detail, target: String
    let index: Int
}

// The Bee program owns matching, ordering, address expansion and command labels.
func choices(for query: String, tabs: [[String:String]]) -> [Choice] {
    guard query.utf8.count <= 8192, let dir = Bundle.main.resourceURL else { return [] }
    let input = Pipe(), output = Pipe()
    let child = Process()
    child.executableURL = dir.appendingPathComponent("hive-commands")
    child.standardInput = input; child.standardOutput = output
    let payload: [String:Any] = ["query":query, "tabs":tabs]
    guard let data = try? JSONSerialization.data(withJSONObject:payload) else { return [] }
    do { try child.run() } catch { return [] }
    input.fileHandleForWriting.write(data); input.fileHandleForWriting.closeFile()
    let result = output.fileHandleForReading.readDataToEndOfFile()
    child.waitUntilExit()
    return (try? JSONDecoder().decode([Choice].self, from:result)) ?? []
}
