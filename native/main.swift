import AppKit

let app = NSApplication.shared
let browser = Browser()
app.delegate = browser
app.setActivationPolicy(.regular)
app.run()
