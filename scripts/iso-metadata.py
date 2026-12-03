#!/usr/bin/env python3
"""Refresh Mint/Casper package manifests and media checksums."""

import argparse
import hashlib
import re
from pathlib import Path


def package(line):
    return line.split()[0].split(":")[0]


def manifest(casper, original):
    live = (casper / "filesystem.manifest").read_text().splitlines()
    desktop = casper / "filesystem.manifest-desktop"
    remove = casper / "filesystem.manifest-remove"
    if remove.exists():
        removed = {
            package(line) for line in remove.read_text().splitlines()
            if line.strip() and not line.startswith("#")
        }
    elif desktop.exists():
        upstream = {package(line) for line in original.read_text().splitlines() if line.strip()}
        upstream_desktop = {package(line) for line in desktop.read_text().splitlines() if line.strip()}
        removed = upstream - upstream_desktop
    else:
        raise SystemExit("Missing upstream installer package removal policy")
    removed.add("grub-pc")
    removed.difference_update({"grub-pc-bin", "grub-efi-amd64-bin", "grub-common", "grub2-common"})
    removed.update(
        package(line) for line in live
        if package(line).startswith("ubiquity") or package(line).startswith("casper")
    )
    installed = [line for line in live if package(line) not in removed]
    desktop.write_text("".join(f"{line}\n" for line in installed))
    remove.write_text("".join(f"{name}\n" for name in sorted(removed & {package(line) for line in live})))


def boot_menus(iso):
    grub = iso / "boot/grub/grub.cfg"
    isolinux = iso / "isolinux/live.cfg"
    for file, block in (
        (grub, r'(?m)^menuentry "OEM install[^\n]*\n(?:[^\n]*\n)*?^\}\n'),
        (isolinux, r"(?m)^label oem\n(?:[ \t][^\n]*\n)+\n?"),
    ):
        source, count = re.subn(block, "", file.read_text())
        if count != 1:
            raise SystemExit(f"{file}: expected one OEM boot entry")
        source = source.replace("Start Linux Mint 22.3 Cinnamon 64-bit", "Start LinuxMintUsb (KDE Plasma)")
        source = source.replace("Start Linux Mint", "Start LinuxMintUsb (KDE Plasma)") if file == isolinux else source
        file.chmod(0o644)
        file.write_text(source)


def checksums(iso):
    index = iso / "md5sum.txt"
    entries = {}
    for line in index.read_text().splitlines():
        if line.strip():
            digest, path = line.split(maxsplit=1)
            entries[path.removeprefix("*").removeprefix("./")] = digest
    changed = [
        path for path in (iso / "casper").iterdir()
        if path.is_file() and (path.name.startswith("filesystem.") or path.name in {"vmlinuz", "initrd.lz"})
    ]
    changed += [iso / "boot/grub/grub.cfg", iso / "isolinux/live.cfg"]
    for path in changed:
        with path.open("rb") as stream:
            entries[path.relative_to(iso).as_posix()] = hashlib.file_digest(stream, "md5").hexdigest()
    index.write_text("".join(f"{digest}  ./{path}\n" for path, digest in sorted(entries.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("manifest", "boot-menus", "checksums"))
    parser.add_argument("path", type=Path)
    parser.add_argument("original", nargs="?", type=Path)
    args = parser.parse_args()
    if args.operation == "manifest":
        manifest(args.path, args.original)
    elif args.operation == "boot-menus":
        boot_menus(args.path)
    else:
        checksums(args.path)


if __name__ == "__main__":
    main()
