#!/usr/bin/env python3
"""Fail closed if any arm64 device image in an IPA declares a minimum OS newer than iOS 15."""
import argparse
import json
import plistlib
import struct
import zipfile


def version(value):
    return tuple(int(x) for x in value.split(".")) + (0,) * (3 - len(value.split(".")))


def macho_versions(data):
    if len(data) < 8:
        return []
    magic = struct.unpack_from(">I", data)[0]
    if magic in (0xCAFEBABE, 0xCAFEBABF):
        wide = magic == 0xCAFEBABF
        result = []
        for index in range(struct.unpack_from(">I", data, 4)[0]):
            at = 8 + index * (32 if wide else 20)
            offset, size = struct.unpack_from(">QQ" if wide else ">II", data, at + 8)
            result.extend(macho_versions(data[offset:offset + size]))
        return result
    if magic in (0xCFFAEDFE, 0xCEFAEDFE):
        endian = "<"
        is64 = magic == 0xCFFAEDFE
    elif magic in (0xFEEDFACF, 0xFEEDFACE):
        endian = ">"
        is64 = magic == 0xFEEDFACF
    else:
        return []
    cpu = struct.unpack_from(endian + "I", data, 4)[0]
    commands = struct.unpack_from(endian + "I", data, 16)[0]
    offset = 32 if is64 else 28
    versions = []
    for _ in range(commands):
        command, size = struct.unpack_from(endian + "II", data, offset)
        if size < 8 or offset + size > len(data):
            raise ValueError("Malformed Mach-O load command")
        if command == 0x32:
            platform, minimum = struct.unpack_from(endian + "II", data, offset + 8)
            if platform == 2 and cpu == 0x0100000C:
                versions.append((minimum >> 16, minimum >> 8 & 255, minimum & 255))
        elif command == 0x25 and cpu == 0x0100000C:
            minimum = struct.unpack_from(endian + "I", data, offset + 8)[0]
            versions.append((minimum >> 16, minimum >> 8 & 255, minimum & 255))
        offset += size
    return versions


def verify(path, maximum):
    failures, images = [], []
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        app_plists = [n for n in names if n.startswith("Payload/") and n.count("/") == 2 and n.endswith(".app/Info.plist")]
        if len(app_plists) != 1:
            raise ValueError("Expected exactly one app Info.plist")
        app_info = plistlib.loads(archive.read(app_plists[0]))
        if version(app_info.get("MinimumOSVersion", "999")) > maximum:
            failures.append("App MinimumOSVersion exceeds iOS 15")
        for name in names:
            if not name.startswith("Payload/") or name.endswith("/"):
                continue
            data = archive.read(name)
            if name.endswith("Info.plist"):
                try:
                    info = plistlib.loads(data)
                    minimum = info.get("MinimumOSVersion")
                    if minimum and version(minimum) > maximum:
                        failures.append(f"{name}: MinimumOSVersion {minimum}")
                except plistlib.InvalidFileException:
                    pass
            minima = macho_versions(data)
            if minima:
                highest = max(minima)
                images.append({"path": name, "minimumOS": ".".join(map(str, highest))})
                if highest > maximum:
                    failures.append(f"{name}: Mach-O minOS {highest}")
        app_prefix = app_plists[0].rsplit("/", 1)[0]
        app_binary = app_prefix + "/" + app_info["CFBundleExecutable"]
        if not any(item["path"] == app_binary for item in images):
            failures.append("No arm64 iOS load command found in app executable")
    return {"passed": not failures, "images": images, "failures": failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("ipa")
    parser.add_argument("--max-ios", default="15.0")
    args = parser.parse_args()
    result = verify(args.ipa, version(args.max_ios))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(not result["passed"])
