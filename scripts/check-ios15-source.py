#!/usr/bin/env python3
"""Conservative source guardrails; this is NOT a Swift compiler or an availability checker."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
failures = []
checks = {
    r"\bNavigationStack\s*[({]": "use NBNavigationStack",
    r"\bNavigationPath\s*[(]": "use NBNavigationPath",
    r"\bNavigationLink\s*\(value:": "use NBNavigationLink",
    r"(?<!nb)\bnavigationDestination\s*\(": "use nbNavigationDestination",
    r"Task\.sleep\(for\s*:": "use Task.compatSleep",
    r"\bDuration\s*=": "use CompatDelay",
    r"\.scrollIndicators\s*\(": "use compatHideScrollIndicators",
    r"\.scrollDisabled\s*\(": "use compatScrollDisabled",
    r"\.scrollContentBackground\s*\(": "use compatScrollContentBackground",
    r"\.scrollDismissesKeyboard\s*\(": "use compatScrollDismissesKeyboard",
    r"\.persistentSystemOverlays\s*\(": "use compatPersistentSystemOverlays",
    r"\.toolbar\(\.hidden,\s*for:": "use compatibility bar modifiers",
    r"withAnimation\(\.snappy\)": "use compatSnappy",
    r"\.onTapGesture\(coordinateSpace:": "use compatOnTapLocation",
}
compat_files = {"Compat15.swift", "CompatShapeFill.swift", "CompatAssetImage.swift", "CompatShareLink.swift"}
count = 0
for folder in ("STV", "STVTests", "STVUITests"):
    for path in (ROOT / folder).rglob("*.swift"):
        count += 1
        if path.name in compat_files:
            continue
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if line.lstrip().startswith("//"):
                continue
            for pattern, advice in checks.items():
                if re.search(pattern, line):
                    failures.append(f"{path.relative_to(ROOT)}:{number}: {advice}")
        text = path.read_text()
        if re.search(r"\b(?:NBNavigationStack|NBNavigationPath|NBNavigationLink|nbNavigationDestination)\b", text):
            if "import NavigationBackport" not in text:
                failures.append(f"{path.relative_to(ROOT)}: missing NavigationBackport import")

if 'iOS: "15.0"' not in (ROOT / "project.yml").read_text():
    failures.append("project.yml: expected iOS 15.0 deployment target")
for package in ("QuickJS", "PythonHost"):
    if ".iOS(.v15)" not in (ROOT / "Packages" / package / "Package.swift").read_text():
        failures.append(f"{package}: expected iOS 15 platform")
for name in ("LICENSE", "Package.swift", "Sources", "Tests"):
    if not (ROOT / "Packages/NavigationBackport" / name).exists():
        failures.append(f"vendored NavigationBackport is incomplete: {name}")
if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"PASS: {count} Swift source files scanned; iOS 15 source guardrails satisfied.")
print("This does not verify SDK types, runtime behavior, or binary dependencies. Run Xcode and IPA checks.")
