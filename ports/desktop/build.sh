#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/input" .build
path=org/jsoup/jsoup/1.18.3/jsoup-1.18.3.jar
curl -fsSL "https://repo.maven.apache.org/maven2/$path" -o "$work/input/jsoup.jar" ||
  curl -fsSL "https://maven-central.storage-download.googleapis.com/maven2/$path" -o "$work/input/jsoup.jar"
(cd "$work/input" && echo '5be1ccd3228ae5fd6eed1bd6d827bac2bc65b91c20e9957d16ea65f739f15302  jsoup.jar' | sha256sum -c -)
javac -encoding UTF-8 --release 17 -cp "$work/input/jsoup.jar" -d "$work/classes" ports/shared/*.java ports/desktop/Hive.java
echo 'Class-Path: jsoup.jar' > "$work/manifest"
jar --create --file "$work/input/Hive.jar" --manifest "$work/manifest" --main-class io.tensetti.hive.Hive -C "$work/classes" .
(cd "$work/input" && java -ea -cp Hive.jar io.tensetti.hive.ReaderTest)
jpackage --name QueensHive --type app-image --input "$work/input" --main-jar Hive.jar --add-modules java.desktop,java.prefs,jdk.crypto.ec --dest .build
tar -czf .build/QueensHive.tar.gz -C .build QueensHive
