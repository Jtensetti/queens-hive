"""Produce a candidate fdroiddata recipe for committed, licensed source only."""
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[2]

def git(*args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

def recipe(revision, license_id, name, number):
    return f"""Categories:
  - Internet
License: {license_id}
SourceCode: https://github.com/Jtensetti/queens-hive
IssueTracker: https://github.com/Jtensetti/queens-hive/issues

AutoName: Queen’s Hive
Summary: Read text and follow links across HTTPS pages in tabs
Description: |-
    Swedish reading mode with back and forward history in each tab.
    It offers simple HTTPS site searches. JavaScript, general forms,
    images and logins are unavailable.

RepoType: git
Repo: https://github.com/Jtensetti/queens-hive.git

Builds:
  - versionName: '{name}'
    versionCode: {number}
    commit: {revision}
    subdir: ports/android
    gradle:
      - yes

AutoUpdateMode: None
UpdateCheckMode: None
CurrentVersion: '{name}'
CurrentVersionCode: {number}"""

if __name__ == "__main__":
    if git("status","--porcelain","--","ports/android","ports/shared"):
        raise SystemExit("Commit changes to the reader first.")
    ids = set()
    for path in git("ls-files","ports/android","ports/shared").splitlines():
        content = (root / path).read_text()
        match = re.search(r"SPDX-License-Identifier: ([a-zA-Z0-9.+-]+)",content)
        if not match:
            raise SystemExit(f"Missing approved license in {path}")
        ids.add(match[1])
    if len(ids) != 1 or not ids.issubset({"Apache-2.0","GPL-3.0-only","GPL-3.0-or-later"}):
        raise SystemExit("Review licenses before creating a recipe.")
    gradle = (root / "ports/android/build.gradle").read_text()
    if "applicationId 'io.tensetti.hive.reader'" not in gradle:
        raise SystemExit("Unexpected package ID")
    name = re.search(r"versionName '([0-9.]+)'",gradle)[1]
    number = int(re.search(r"versionCode (\d+)",gradle)[1])
    print(recipe(git("rev-parse","HEAD"),ids.pop(),name,number))
