#!/usr/bin/env python3
"""Limit Ubiquity and both GRUB targets to one isolated USB disk."""

from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
from string import Template
import subprocess
import sys

BIOS = "21686148-6449-6e6f-744e-656564454649"
EFI = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
LINUX = "0fc63daf-8483-4772-8e79-3d69d8477de4"
MIB = 1024 * 1024


def run(*args, capture=False):
    return subprocess.run(args, check=True, text=True, capture_output=capture).stdout


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def mount_source(path):
    result = subprocess.run(
        ("findmnt", "-nro", "SOURCE", "--mountpoint", str(path)),
        check=False, capture_output=True, text=True,
    )
    if result.returncode == 1:
        return None
    result.check_returncode()
    source = result.stdout.strip()
    return os.path.realpath(source) if source.startswith("/dev/") else source


def storage():
    run("udevadm", "settle", "--timeout=15")
    source = mount_source("/cdrom")
    require(source and source.startswith("/dev/"), "Boot from a dedicated optical or directly written ISO USB.")
    topology = json.loads(run(
        "lsblk", "--json", "--tree", "--paths", "--bytes", "--output",
        "PATH,TYPE,TRAN,RO,PTTYPE,PARTTYPE,FSTYPE,PARTN,SIZE,UUID,MOUNTPOINTS",
        capture=True,
    ))["blockdevices"]

    devices = [d for d in topology if d["type"] not in {"loop", "zram"}]
    media = [
        d for d in devices
        if d["path"] == source or any(p["path"] == source for p in d.get("children", []))
    ]
    require(len(media) == 1, "The single live installer device could not be identified.")
    live = media[0]
    targets = [d for d in devices if d is not live]
    require(
        len(targets) == 1 and targets[0]["type"] == "disk"
        and targets[0]["tran"] == "usb" and not targets[0]["ro"]
        and not targets[0]["path"].startswith("/dev/nvme"),
        "Expose only the live media and one writable USB target. Disconnect other disks or use USB passthrough in a VM.",
    )
    disk = targets[0]
    require(live["type"] == "rom" or (live["type"] == "disk" and live["tran"] == "usb"),
            "The live source must be optical media or USB.")
    if live["type"] == "disk":
        for node in [live, *live.get("children", [])]:
            if not node["ro"]:
                run("blockdev", "--setro", node["path"])

    for efi_var in Path("/sys/firmware/efi/efivars").glob("SecureBoot-*"):
        require(efi_var.read_bytes()[4:5] == b"\x00",
                "Disable Secure Boot for the unsigned portable EFI loader, or install in a VM.")
    return disk


def layout(disk):
    require(disk["pttype"] == "gpt", "Create a GPT partition table on the USB target first.")
    partitions = sorted(disk.get("children", []), key=lambda entry: entry["partn"] or 0)
    require(len(partitions) == 3 and all(p["type"] == "part" and not p.get("children") and not p["ro"]
                                        for p in partitions), "Expected three writable GPT partitions.")
    bios, esp, root = partitions
    require(
        [p["partn"] for p in partitions] == [1, 2, 3]
        and bios["parttype"] == BIOS and bios["size"] >= 2 * MIB and not bios["fstype"]
        and esp["parttype"] == EFI and esp["fstype"] == "vfat" and esp["size"] >= 512 * MIB
        and root["parttype"] == LINUX and root["fstype"] == "ext4" and root["size"] >= 24 * 1024 * MIB,
        "Expected BIOS boot, FAT32 ESP (512 MiB or more), then ext4 root (24 GiB or more). See README.",
    )
    return esp, root


def preflight():
    disk = storage()
    layout(disk)
    for part in disk["children"]:
        for mount in part.get("mountpoints") or []:
            require(mount is None, f"Unmount {part['path']} before installation.")
    print(f"Verified installer target: {disk['path']}")


def install(target):
    require(target == Path("/target") and target.resolve() == target, "Unexpected Ubiquity mount root.")
    disk = storage()
    esp, root = layout(disk)
    mountpoint = target / "boot/efi"
    require(mount_source(target) == root["path"], "Ubiquity root does not match the USB root partition.")
    require((target / "boot").resolve() == (target / "boot") and mountpoint.resolve() == mountpoint,
            "The target boot path contains a symbolic link.")
    require(mount_source(target / "boot") is None, "A separate /boot partition is unsupported.")
    existing = mount_source(mountpoint)
    require(existing in (None, esp["path"]), "Ubiquity mounted an unexpected EFI partition.")
    for p in (esp, root):
        for mount in p.get("mountpoints") or []:
            require(mount in (None, str(target), str(mountpoint)), f"Unexpected mount or active swap on {p['path']}.")
    require(re.fullmatch(r"[a-fA-F0-9-]{36}", root["uuid"] or "")
            and re.fullmatch(r"[a-fA-F0-9]{4}-[a-fA-F0-9]{4}", esp["uuid"] or ""),
            "Missing root or FAT32 UUID.")
    with ExitStack() as mounts:
        if existing is None:
            mountpoint.mkdir(parents=True, exist_ok=True)
            run("mount", "-t", "vfat", "-o", "umask=0077", esp["path"], str(mountpoint))
            mounts.callback(run, "umount", str(mountpoint))
        require(mount_source(mountpoint) == esp["path"], "Could not verify the mounted USB ESP.")
        for path in ("/dev", "/proc", "/sys", "/run"):
            destination = str(target) + path
            if mount_source(destination) is None:
                run("mount", "--bind", path, destination)
                mounts.callback(run, "umount", destination)
        for name in ("swapfile", "swap.img"):
            require(not (target / name).exists(), "Unexpected swapfile. Format the ext4 target and retry.")
        template = Template((target / "usr/share/mintusb/fstab").read_text())
        fstab = target / "etc/fstab"
        staged = fstab.with_name("fstab.mintusb")
        staged.write_text(template.substitute(ROOT_UUID=root["uuid"], ESP_UUID=esp["uuid"]))
        staged.chmod(0o644)
        staged.replace(fstab)
        (target / "etc/sddm.conf.d/99-mintusb-live.conf").unlink(missing_ok=True)

        # Verify topology again immediately before the first GRUB write.
        require(storage()["path"] == disk["path"], "USB target changed during installation.")
        run("chroot", str(target), "grub-install", "--target=x86_64-efi",
            "--efi-directory=/boot/efi", "--bootloader-id=MintKDE",
            "--removable", "--no-nvram", "--no-uefi-secure-boot", "--recheck")
        run("chroot", str(target), "grub-install", "--target=i386-pc", "--recheck", disk["path"])
        run("chroot", str(target), "apt-mark", "manual",
            "grub-common", "grub2-common", "grub-pc-bin", "grub-efi-amd64-bin")
        run("chroot", str(target), "update-grub")
        for path in ("boot/efi/EFI/BOOT/BOOTX64.EFI", "boot/grub/grub.cfg", "boot/grub/i386-pc/normal.mod"):
            require((target / path).is_file() and (target / path).stat().st_size,
                    f"Missing generated boot file: {path}")


def main():
    try:
        if sys.argv[1:] == ["preflight"]:
            preflight()
        elif sys.argv[1:] == ["topology"]:
            storage()
        elif sys.argv[1:] == ["install", "/target"]:
            install(Path(sys.argv[2]))
        else:
            raise RuntimeError("Usage: storage.py preflight | topology | install /target")
        return 0
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as error:
        print(f"LinuxMintUsb storage safety check: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
