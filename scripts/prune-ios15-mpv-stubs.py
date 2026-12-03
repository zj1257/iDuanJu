#!/usr/bin/env python3
"""Remove only proven MPVKit 1.0.0 codeless iOS 100 stubs from a staged IPA app.

The strict IPA verifier stays separate. No binary or plist is rewritten. A new
Xcode output shape must be reviewed rather than silently treated as a stub.
"""
import argparse
from pathlib import Path, PurePosixPath
import plistlib
import re
import shlex
import shutil
import struct
import sys

# The frameworks in run 127461920880. MoltenVK is a .a; TDLib is not in scope.
MPVKIT = frozenset("""
Libass Libavcodec Libavdevice Libavfilter Libavformat Libavutil Libbluray
Libcrypto Libdav1d Libdovi Libfreetype Libfribidi Libharfbuzz Libmpv Libplacebo
Libshaderc_combined Libssl Libswresample Libswscale Libuavs3d Libuchardet
Libunibreak gmp gnutls hogweed lcms2 nettle
""".split())
ARM64 = 0x0100000C
FAT_MAGIC = {b"\xca\xfe\xba\xbe": (">", False), b"\xca\xfe\xba\xbf": (">", True),
             b"\xbe\xba\xfe\xca": ("<", False), b"\xbf\xba\xfe\xca": ("<", True)}
MACH_MAGIC = {b"\xcf\xfa\xed\xfe": ("<", True), b"\xfe\xed\xfa\xcf": (">", True),
              b"\xce\xfa\xed\xfe": ("<", False), b"\xfe\xed\xfa\xce": (">", False)}
LOAD_DYLIBS = {0xC, 0x80000018, 0x8000001F, 0x20, 0x80000023, 0x10}
STUB_TARGET = "arm64-apple-ios100.0"
STUB_MINIMA = {"100.0", "100.0.0"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def slices(data):
    """Yield (fat cputype, image) or (None, thin image), without copying a slice."""
    form = FAT_MAGIC.get(bytes(data[:4]))
    if form is None:
        yield None, data
        return
    endian, wide = form
    count, = struct.unpack_from(endian + "I", data, 4)
    fmt = endian + ("iiQQII" if wide else "iiIII")
    step = struct.calcsize(fmt)
    table_end = 8 + count * step
    require(0 < count <= 32 and table_end <= len(data), "invalid FAT header")
    seen = []
    for i in range(count):
        cpu, _, offset, length, *_ = struct.unpack_from(fmt, data, 8 + i * step)
        end = offset + length
        require(table_end <= offset < end <= len(data), "invalid FAT slice bounds")
        require(all(end <= a or offset >= b for a, b in seen), "overlapping FAT slices")
        seen.append((offset, end))
        yield cpu, data[offset:end]


def load_commands(data):
    endian, wide = MACH_MAGIC[bytes(data[:4])]
    cpu, _, filetype, count, length = struct.unpack_from(endian + "5I", data, 4)
    at = 32 if wide else 28
    end = at + length
    require(end <= len(data) and count <= length // 8, "invalid Mach-O load command table")
    commands = []
    for _ in range(count):
        op, size = struct.unpack_from(endian + "2I", data, at)
        require(size >= 8 and size % 4 == 0 and at + size <= end, "invalid Mach-O load command")
        commands.append((op, data[at:at + size]))
        at += size
    require(at == end, "Mach-O load command length mismatch")
    return endian, wide, cpu, filetype, commands


def dylib_name(cmd, endian):
    name_at, = struct.unpack_from(endian + "I", cmd, 8)
    require(12 <= name_at < len(cmd), "invalid dylib name offset")
    raw = bytes(cmd[name_at:])
    name, nul, _ = raw.partition(b"\0")
    require(bool(name and nul), "missing dylib name")
    return name.decode("utf-8")


def window(data, offset, size):
    require(offset + size <= len(data), "Mach-O link-edit data out of bounds")
    return data[offset:offset + size]


def check_empty_fixups(data, cmd):
    offset, size = struct.unpack_from("<2I", cmd, 8)
    if not size:
        return
    payload = window(data, offset, size)
    ver, starts, imports, symbols, count, _, _ = struct.unpack_from("<7I", payload)
    require(ver == 0 and count == 0 and 28 <= starts <= len(payload) - 4,
            "stub contains chained fixup imports or unrecognized fixups")
    require(imports <= len(payload) and symbols <= len(payload), "invalid chained fixups")
    count_segments, = struct.unpack_from("<I", payload, starts)
    require(not any(window(payload, starts + 4, 4 * count_segments)), "stub contains chained fixups")


def empty_stub(binary):
    """Return the install ID only for an empty arm64 device dylib at iOS 100.0."""
    parts = list(slices(memoryview(binary)))
    require(len(parts) == 1, "stub has multiple Mach-O slices")
    fat_cpu, data = parts[0]
    endian, wide, cpu, kind, commands = load_commands(data)
    require((endian, wide, cpu, kind) == ("<", True, ARM64, 6) and fat_cpu in (None, ARM64),
            "not a single arm64 dylib")
    build_versions, ids = [], []
    for op, cmd in commands:
        if op == 0x19:  # LC_SEGMENT_64: __TEXT and its zero-length __text are normal.
            count, = struct.unpack_from("<I", cmd, 64)
            require(len(cmd) == 72 + 80 * count, "invalid Mach-O section table")
            for i in range(count):
                size, = struct.unpack_from("<Q", cmd, 72 + 80 * i + 40)
                require(size == 0, "stub contains a nonempty Mach-O section")
        elif op == 0x32:  # LC_BUILD_VERSION
            build_versions.append(struct.unpack_from("<2I", cmd, 8))
        elif op == 0xD:  # LC_ID_DYLIB is the stub's identity, not a dependency.
            ids.append(dylib_name(cmd, endian))
        elif op == 0xC:
            require(dylib_name(cmd, endian) == "/usr/lib/libSystem.B.dylib", "stub loads a non-system library")
        elif op == 0x2:  # LC_SYMTAB: permit only linker bookkeeping, never real symbols.
            off, count, stroff, size = struct.unpack_from("<4I", cmd, 8)
            entries = window(data, off, 16 * count)
            names = window(data, stroff, size)
            for i in range(count):
                idx, symbol_type, _, _, _ = struct.unpack_from("<IBBHQ", entries, 16 * i)
                require(idx < size, "invalid stem symbol string table")
                name, nul, _ = bytes(names[idx:]).partition(b"\0")
                require(nul and not (symbol_type & 0xe0) and name in (b"__mh_dylib_header", b"___dso_handle"),
                        "stub contains an unexpected symbol")
        elif op == 0xB:  # LC_DYSYMTAB: no indirect symbols, relocations, TOC or module references.
            fields = struct.unpack_from("<18I", cmd, 8)
            require(not any(fields[7::2]), "stub contains dynamic symbol bookkeeping for real code")
        elif op in (0x22, 0x80000022):  # LC_DYLD_INFO[_ONLY]
            fields = struct.unpack_from("<10I", cmd, 8)
            require(not any(any(window(data, off, size)) for off, size in zip(fields[::2], fields[1::2])),
                    "stub contains exports, imports or relocations")
        elif op in (0x26, 0x29, 0x80000033):  # function starts, data in code, exports trie
            off, size = struct.unpack_from("<2I", cmd, 8)
            require(not any(window(data, off, size)), "stub contains functions, data-in-code or exports")
        elif op == 0x80000034:  # LC_DYLD_CHAINED_FIXUPS may encode an empty table.
            check_empty_fixups(data, cmd)
        elif op == 0x2C:  # LC_ENCRYPTION_INFO_64 (not normally emitted for these stubs).
            require(struct.unpack_from("<I", cmd, 16)[0] == 0, "stub is encrypted")
        else:
            require(op in (0x1B, 0x1D, 0x2A), f"unexpected stub load command 0x{op:x}")
    require(build_versions == [(2, 100 << 16)] and len(ids) == 1, "stub is not an iOS 100.0 device image")
    return ids[0]


def logged_stubs(log, built_app, artifacts):
    """Match this build's copy, empty-source compile, dylib link and lipo output."""
    lines = [re.sub(r"^\d{4}-\d\d-\d\dT\S+Z\s", "", line).strip()
             for line in log.read_text(encoding="utf-8-sig", errors="replace").splitlines()]
    require(any(re.fullmatch(r"MPVKit: https://github\.com/mpvkit/MPVKit(?:\.git)? @ 1\.0\.0", line)
                for line in lines), "build log does not show MPVKit 1.0.0")
    require("** BUILD SUCCEEDED **" in lines, "device build did not finish successfully")
    linked, stubs = set(), {}
    for i, line in enumerate(lines):
        if line.startswith("Ld ") and "/STV.app/STV normal " in line:
            for candidate in lines[i+1:i+4]:
                if " -target arm64-apple-ios15.0 " not in candidate:
                    continue
                args = shlex.split(candidate)
                if "-o" in args and Path(args[args.index("-o") + 1]).resolve() == built_app / "STV":
                    linked.update(v for k, v in zip(args, args[1:]) if k == "-framework")
        if not (line.startswith("Copy ") and ".app/Frameworks/" in line and "/artifacts/mpvkit/" in line):
            continue
        block = lines[i+1:i+7]
        if len(block) != 6 or not block[1].startswith("builtin-copy ") or not block[2].startswith(
                "note: Injecting stub binary into codeless framework"):
            continue
        copy, compile, link, lipo = map(shlex.split, (block[1], *block[3:]))
        src = Path(copy[-2])
        name = src.stem
        expected = artifacts / name / f"{name}.xcframework" / "ios-arm64" / f"{name}.framework"
        if name not in MPVKIT or src.resolve() != expected.resolve():
            continue
        out = built_app / "Frameworks" / src.name / name
        if ("-remove-static-executable" not in copy or Path(copy[-1]).resolve() != out.parent.parent
                or not compile or not link or not lipo
                or Path(compile[0]).name != "clang" or Path(link[0]).name != "clang"
                or not {"-c", "/dev/null", STUB_TARGET}.issubset(compile) or "-o" not in compile
                or not {"-dynamiclib", STUB_TARGET}.issubset(link) or "-o" not in link
                or compile[compile.index("-o") + 1] not in link
                or Path(lipo[0]).name != "lipo" or "-create" not in lipo or "-output" not in lipo
                or Path(lipo[lipo.index("-output") + 1]).resolve() != out
                or link[link.index("-o") + 1] not in lipo):
            continue
        stubs[name] = (expected, link[link.index("-o") + 1])
    return linked, stubs


def flat_framework(path, name, original=False):
    require(path.is_dir() and not path.is_symlink(), "not a flat framework directory")
    allowed = {name, "Info.plist", "_CodeSignature"}
    if original:
        # Build-time module material, explicitly excluded by Xcode's copy command.
        allowed |= {"Headers", "PrivateHeaders", "Modules"}
    entries = {p.name: p for p in path.iterdir()}
    require({name, "Info.plist"} <= entries.keys() <= allowed,
            "framework has unexpected entries or potentially required resources: "
            + ", ".join(sorted(entries.keys() - allowed)))
    for key in (name, "Info.plist"):
        require(entries[key].is_file() and not entries[key].is_symlink(), f"invalid {key}")
    if "_CodeSignature" in entries:
        signature = entries["_CodeSignature"]
        require(signature.is_dir() and not signature.is_symlink()
                and all(p.name == "CodeResources" and p.is_file() and not p.is_symlink()
                        for p in signature.iterdir()), "unexpected framework signature layout")
    info = plistlib.loads(entries["Info.plist"].read_bytes())
    require(info.get("CFBundleExecutable") == name and info.get("CFBundlePackageType") == "FMWK"
            and isinstance(info.get("CFBundleIdentifier"), str) and bool(info["CFBundleIdentifier"])
            and info.get("MinimumOSVersion") in STUB_MINIMA,
            "framework metadata does not match the known iOS 100.0 wrapper")
    return info["CFBundleIdentifier"], entries[name]


def check_static_archive(binary):
    with binary.open("rb") as f:
        data = f.read()
    parts = list(slices(memoryview(data)))
    require(len(parts) == 1 and parts[0][0] in (None, ARM64) and bytes(parts[0][1][:8]) == b"!<arch>\n",
            "MPVKit device input is not a static archive")


def app_files(app, excluded):
    """Read only the staged tree, never follow symlinks, and omit proven empty wrappers."""
    pending = [app]
    while pending:
        for path in pending.pop().iterdir():
            if path in excluded:
                continue
            require(not path.is_symlink(), f"unexpected symlink in staged app: {path.relative_to(app)}")
            if path.is_dir():
                pending.append(path)
            else:
                require(path.is_file(), f"not a regular file: {path.relative_to(app)}")
                yield path


def check_references(app, candidates, excluded):
    names = {name.casefold() for name in candidates}
    ids = {install_id.casefold() for _, install_id in candidates.values()}
    markers = [f"{name}.framework" for name in names]
    markers.extend(identifier for identifier, _ in candidates.values())
    # Check literal runtime paths / bundle identifiers, but not linker debug strings in __LINKEDIT.
    marker = re.compile(b"|".join(re.escape(x.encode()) for x in markers), re.IGNORECASE)
    for path in app_files(app, excluded):
        binary = path.read_bytes()
        def no_literal(data):
            hit = marker.search(data)
            require(hit is None, f"{path.relative_to(app)} contains a reference to {hit[0].decode() if hit else ''}")

        if binary[:4] not in MACH_MAGIC and binary[:4] not in FAT_MAGIC:
            no_literal(binary)
            continue
        # A Java class shares the FAT magic. Only recognize it as FAT if it has a valid slice table.
        if binary.startswith(b"\xca\xfe\xba\xbe") and path.suffix == ".class":
            no_literal(binary)
            continue
        for _, part in slices(memoryview(binary)):
            require(bytes(part[:4]) in MACH_MAGIC, f"unreadable Mach-O slice in {path.relative_to(app)}")
            endian, _, _, _, commands = load_commands(part)
            for op, cmd in commands:
                if op in LOAD_DYLIBS:
                    library = dylib_name(cmd, endian).casefold()
                    components = PurePosixPath(library).parts
                    wrappers = {f"{name}.framework" for name in names}
                    require(library not in ids and PurePosixPath(library).name not in names
                            and not wrappers.intersection(components),
                            f"{path.relative_to(app)} dynamically loads {library}")
                if op in (0x1, 0x19):  # LC_SEGMENT[_64]: scan mapped non-debug sections for dlopen/Bundle literals.
                    large = op == 0x19
                    header, step = (72, 80) if large else (56, 68)
                    count, = struct.unpack_from(endian + "I", cmd, header - 8)
                    require(len(cmd) == header + step * count, "invalid Mach-O section table")
                    for i in range(count):
                        pos = header + i * step
                        size, offset = struct.unpack_from(endian + ("QI" if large else "II"), cmd,
                                                          pos + (40 if large else 36))
                        flags, = struct.unpack_from(endian + "I", cmd, pos + (64 if large else 56))
                        if size and offset and flags & 0xff not in (1, 12, 18) and not (flags & 0x02000000):
                            no_literal(window(part, offset, size))


def prune(staged_app, derived_data, log):
    require(staged_app.name == "STV.app" and staged_app.parent.name == "Payload" and not staged_app.is_symlink(),
            "expected the staged Payload/STV.app")
    staged_app = staged_app.resolve(strict=True)
    built_app = (derived_data / "Build/Products/Release-iphoneos/STV.app").resolve(strict=True)
    require(staged_app != built_app, "will not modify the Xcode build product")
    frameworks = staged_app / "Frameworks"
    require(frameworks.is_dir() and not frameworks.is_symlink(), "missing staged Frameworks directory")
    staged = {name: frameworks / f"{name}.framework" for name in MPVKIT}
    present = {name: path for name, path in staged.items() if path.exists() or path.is_symlink()}
    if not present:
        print("No known MPVKit wrapper present; the strict IPA verifier still runs.", flush=True)
        return []
    artifacts = (derived_data / "SourcePackages/artifacts/mpvkit").resolve(strict=True)
    linked, stubs = logged_stubs(log, built_app, artifacts)
    removed, candidates = [], {}
    for name, path in sorted(present.items()):
        try:
            require(name in linked and name in stubs, "no matching static link and codeless-copy evidence in this build's ios.log")
            original, expected_id = stubs[name]
            src_id, src_binary = flat_framework(original, name, original=True)
            ident, binary = flat_framework(path, name)
            require(ident == src_id == "com.mpvkit." + name.replace("_", "-"), "unexpected MPVKit bundle identifier")
            check_static_archive(src_binary)
            install_id = empty_stub(binary.read_bytes())
            require(install_id == expected_id, "stub install ID does not match this build's generated dylib")
            candidates[name] = (ident, install_id)
            removed.append(path)
        except (ValueError, OSError, struct.error, KeyError) as exc:
            raise ValueError(f"preserved {path.name}; refusing to package: {exc}") from exc
    check_references(staged_app, candidates, set(removed))
    # All candidates must pass before any directory is deleted. Only touch the temporary copy.
    for path in removed:
        shutil.rmtree(path)
        print(f"Removed verified empty MPVKit wrapper: Frameworks/{path.name}", flush=True)
    print(f"Removed {len(removed)} codeless wrapper(s); regular frameworks, resources and main binary unchanged.", flush=True)
    return removed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staged_app", type=Path)
    parser.add_argument("derived_data", type=Path)
    parser.add_argument("ios_log", type=Path)
    args = parser.parse_args()
    try:
        prune(args.staged_app, args.derived_data, args.ios_log)
    except (ValueError, OSError, struct.error, KeyError) as exc:
        print(f"MPVKit stub cleanup: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
