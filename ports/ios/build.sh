#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
sdk=${1:-iphonesimulator}
target=arm64-apple-ios16.0
if [ "$sdk" = iphonesimulator ]; then target="$target-simulator"; fi
root=$(xcrun --sdk "$sdk" --show-sdk-path)
app=".build/$sdk/QueensHive.app"
mkdir -p "$app"
xcrun --sdk "$sdk" swiftc -parse-as-library -O -sdk "$root" -target "$target" -module-cache-path .build/ios-modules -I "$root/usr/include/libxml2" -lxml2 ports/ios/{Hive,Reader}.swift -o "$app/QueensHive"
cp ports/ios/Info.plist "$app/"
if [ "$sdk" = iphonesimulator ]; then codesign --force -s - "$app"; fi
