import AppKit

@main
struct AppSmoke {
    static func fail(_ message: String) -> Never {
        FileHandle.standardError.write(Data((message + "\n").utf8))
        exit(1)
    }

    static func descendants(_ view: NSView) -> [NSView] {
        [view] + view.subviews.flatMap(descendants)
    }

    static func until(_ condition: () -> Bool) -> Bool {
        let deadline = Date().addingTimeInterval(15)
        while Date() < deadline {
            if condition() { return true }
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    static func main() {
        let app = NSApplication.shared
        let browser = Browser()
        app.delegate = browser
        app.setActivationPolicy(.accessory)
        app.finishLaunching()
        guard let w = app.windows.first(where: { $0.contentView.map { descendants($0).contains(where: { $0 is Canvas }) } ?? false }),
              let root = w.contentView else { fail("No browser window") }
        guard let canvas = descendants(root).compactMap({ $0 as? Canvas }).first,
              let palette = descendants(root).compactMap({ $0 as? NSTextField }).first(where: { $0.isEditable }),
              let navigation = app.mainMenu?.item(withTitle: "Navigering")?.submenu else { fail("Missing browser controls") }
        func rendered(_ content: String) -> Bool { (canvas.accessibilityValue() as? String)?.contains(content) == true }
        func click(_ title: String) {
            guard let item = navigation.item(withTitle:title), let action = item.action else { fail("Missing menu action") }
            _ = app.sendAction(action, to:item.target, from:item)
        }

        guard until({ rendered("Ny flik") }), palette.isHidden else { fail("Home did not paint, or the palette remained open") }
        click("Ny flik")
        guard !palette.isHidden else { fail("New tab did not open the palette") }
        palette.stringValue = "hive:keys"
        guard let submit = palette.action else { fail("Palette has no submit action") }
        _ = app.sendAction(submit, to:palette.target, from:palette)
        guard until({ rendered("Föregående flik") || rendered("föregående flik") }), palette.isHidden else { fail("Keyboard guide did not paint") }
        guard canvas.find("Öppna"), !canvas.find("ord-som-saknas-123") else { fail("Canvas find failed") }
        click("Bakåt")
        guard until({ rendered("Ny flik") }) else { fail("Tab history failed") }
        click("Framåt")
        guard until({ rendered("föregående flik") }) else { fail("Forward history failed") }
        click("Stäng flik")
        guard until({ rendered("Ny flik") }) else { fail("Closing the tab failed") }
        click("Öppna stängd flik")
        guard until({ rendered("föregående flik") }) else { fail("Tab restore failed") }
        print("PASS native launch, Bee paint, palette, tabs, back and forward")
        withExtendedLifetime(browser) {}
    }
}
