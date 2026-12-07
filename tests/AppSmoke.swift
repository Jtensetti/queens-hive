import AppKit

// Drive the real application run loop. Rendering and navigation complete asynchronously.
final class Probe {
    private var step = 0
    private var deadline = Date().addingTimeInterval(30)

    private func fail(_ message: String) -> Never {
        FileHandle.standardError.write(Data(("UI step \(step): \(message)\n").utf8))
        exit(1)
    }

    private func descendants(_ view: NSView) -> [NSView] {
        [view] + view.subviews.flatMap(descendants)
    }

    func tick() {
        let app = NSApplication.shared
        let views = app.windows.compactMap(\.contentView).flatMap(descendants)
        if Date() > deadline {
            let labels = views.compactMap { ($0 as? NSTextField)?.stringValue }.filter { !$0.isEmpty }
            fail("Timed out. Windows: \(app.windows.map(\.title)). Labels: \(labels)")
        }
        guard let canvas = views.compactMap({$0 as? Canvas}).first,
              let palette = views.compactMap({$0 as? NSTextField}).first(where: {$0.isEditable}),
              let menu = app.mainMenu?.item(withTitle:"Navigering")?.submenu else { return }
        let text = canvas.accessibilityValue() as? String ?? ""
        func click(_ title: String) {
            guard let item = menu.item(withTitle:title), let action = item.action,
                  app.sendAction(action,to:item.target,from:item) else { fail("Unavailable menu action \(title)") }
        }
        switch step {
        case 0:
            guard text.contains("Ny flik"), palette.isHidden else { return }
            click("Ny flik")
            guard !palette.isHidden, let submit = palette.action else { fail("Missing new-tab palette") }
            palette.stringValue = "hive:keys"
            _ = app.sendAction(submit,to:palette.target,from:palette)
        case 1:
            guard text.contains("föregående flik"), palette.isHidden else { return }
            guard canvas.find("Öppna"), !canvas.find("ord-som-saknas-123") else { fail("Text search failed") }
            click("Bakåt")
        case 2:
            guard text.contains("Ny flik") else { return }
            click("Framåt")
        case 3:
            guard text.contains("föregående flik") else { return }
            click("Stäng flik")
        case 4:
            guard text.contains("Ny flik") else { return }
            click("Öppna stängd flik")
        default:
            guard text.contains("föregående flik") else { return }
            print("PASS native launch, Bee paint, palette, search, tabs, back, forward and restore")
            exit(0)
        }
        step += 1
        deadline = Date().addingTimeInterval(20)
    }
}

@main
struct AppSmoke {
    static func main() {
        let app = NSApplication.shared
        let browser = Browser()
        let probe = Probe()
        app.delegate = browser
        app.setActivationPolicy(.regular)
        let timer = Timer.scheduledTimer(withTimeInterval:0.1, repeats:true) { _ in probe.tick() }
        withExtendedLifetime((browser,timer)) { app.run() }
    }
}
