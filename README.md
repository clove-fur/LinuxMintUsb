# LinuxMintUsb

Linux Mint 22.3 "Zena" with KDE Plasma 5.27, the Frosty Glass theme, and Mint's original Ubiquity GTK installer. The installed system is designed for a 64 GB Philips USB 3.2 flash drive. It boots from the same GPT USB in x86-64 UEFI mode and on machines with Legacy BIOS or CSM support.

Frosty Glass uses Kvantum for Qt 5 widgets, rounded Aurorae window decorations, KWin blur and background contrast, and a centered translucent Plasma dock. Move the pointer to the bottom edge to reveal the dock. The live desktop signs in as `mint`. The installed system uses the account and password created in Ubiquity. Leave **Require my password to log in** selected during installation.

## Build locally

Use an amd64 Ubuntu 24.04 or Linux Mint 22.x machine or VM with working Linux mount namespaces, at least 8 GB RAM, and 30 GB free space on a Linux filesystem. Build inside a VM if the host is used for important work. The upstream ISO is pinned to Linux Mint's published SHA-256. APT verifies signed Ubuntu Noble package indexes for the additional packages and retains the original Mint repositories for the installed system.

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  curl wget xorriso isolinux squashfs-tools python3 util-linux
git clone https://github.com/clove-fur/LinuxMintUsb.git
cd LinuxMintUsb
sudo ./build.sh
cd dist
sha256sum --check linuxmint-22.3-kde-usb-amd64.iso.sha256
```

With a copy of the exact official ISO already on disk, use:

```bash
sudo MINT_ISO=/absolute/path/linuxmint-22.3-cinnamon-64bit.iso BUILD_JOBS=4 ./build.sh
```

`MINT_MIRROR` accepts a different HTTPS mirror directory for Mint 22.3. The first download is cached in `.cache/`. The builder verifies the input even when cached, modifies the squashfs in a private mount namespace, rebuilds the matching live initramfs, compresses with Zstandard level 19, and replays the upstream hybrid ISO layout. A release build verifies the BIOS and UEFI El Torito entries, MBR, GPT, and the final checksum before uploading. Package updates from Noble can change the output hash between builds.

Linux Mint 22.3 ships Qt 5 Plasma. Noble provides Kvantum as `qt5-style-kvantum` and `qt5-style-kvantum-themes`. Its standard repositories have no separate `kvantum` or `qt6-style-kvantum` binary package, so this build uses the available native style packages and no third-party package source.

## Build and download from GitHub Actions

1. Open **Actions > Build LinuxMintUsb ISO > Run workflow** on the default branch.
2. Download `linuxmintusb-amd64` from the completed run to get the full ISO and the checksum.
3. You can also download the files under **Releases**. GitHub allows each release asset to be less than 2 GiB. If the release contains numbered ISO parts, download every part and the checksum to the same folder and join them before verification.

```bash
cat linuxmint-22.3-kde-usb-amd64.iso.part[0-9][0-9][0-9] > linuxmint-22.3-kde-usb-amd64.iso
sha256sum --check linuxmint-22.3-kde-usb-amd64.iso.sha256
```

## Isolate the target before installing

Use two separate devices on physical hardware. Write the ISO to a spare installer USB or burn it to optical media. A VM can boot the ISO as a virtual DVD and expose the Philips drive using whole-device USB passthrough. Configure the VM without a virtual hard disk and without host disk passthrough. This is the preferred method when your PC's internal NVMe cannot be disconnected or hidden in firmware. USB passthrough must release the Philips drive from the host before the guest uses it.

On bare metal, disconnect or disable **all** other storage in firmware before booting the installer. Keep Secure Boot disabled for this build's unsigned, removable EFI loader. Use x86-64 UEFI mode when available. Legacy BIOS or CSM works where the firmware offers it. Some USB-C hubs and newer machines offer UEFI boot only.

Start **LinuxMintUsb (KDE Plasma)** from the live media. The installer refuses to start if a host NVMe, SATA disk, or any disk beyond the live medium and one writable USB target is visible. With USB installer media, it marks that source disk and its partitions read-only in the live kernel. It rechecks disk topology before Partman runs, before it commits, and before GRUB writes. Keep the disk set fixed throughout installation. Live media backed by an ISO file on another disk, including loopback and Ventoy, is outside this install path.

## 64 GB GPT partition blueprint

Partitioning erases the selected drive. Verify the USB's model, capacity and transport before formatting. A 64 GB decimal drive is about 59.6 GiB. The endpoint depends on the drive's reported size and GPT reserves space for the backup header.

| GPT slot | Role | Type | Requested offsets | 4 MiB-aligned starts |
| --- | --- | --- | --- | --- |
| 1 | BIOS Boot, no filesystem | `ef02` | 1–3 MiB | 4–8 MiB |
| 2 | EFI System Partition, FAT32 | `ef00` | 3–515 MiB | 8–520 MiB |
| 3 | Root, ext4 | `8300` | 515 MiB–end | 520 MiB–end |

The requested 1, 3 and 515 MiB starts fall on 1 MiB boundaries. Use the rightmost column for logical 4 MiB alignment. Both layouts work with the installer. The controller's physical erase block size is proprietary and can differ from the logical alignment.

From the isolated live desktop, open Konsole and list whole disks:

```bash
lsblk -d -o PATH,TRAN,SIZE,MODEL,SERIAL,RO
findmnt --mountpoint /cdrom
```

In GParted choose the target by its model and capacity, create a **gpt** table, and use **MiB** alignment. Create an unformatted BIOS Boot partition first with `bios_grub`, then a 512 MiB FAT32 partition with `esp`, then an ext4 partition using the remaining space. To get exact offsets instead of relying on GParted's rounding, the following snippet takes a verified whole-disk device and uses starts at 4, 8 and 520 MiB. Unmount any target partitions before running it.

```bash
read -r -p 'Whole Philips USB device path: ' usb
lsblk -o PATH,TRAN,SIZE,TYPE,MODEL,MOUNTPOINTS "$usb"
read -r -p "Type ERASE to replace the partition table on $usb: " confirm
if [[ $confirm == ERASE && $(lsblk -dnro TYPE "$usb") == disk &&
      $(lsblk -dnro TRAN "$usb") == usb ]]; then
    live=$(findmnt -nro SOURCE --mountpoint /cdrom)
    live_disk=$(lsblk -s -nro PATH,TYPE "$live" | awk '$2 == "disk" {print $1; exit}')
    if [[ -z $live || $(realpath -- "$usb") == "$(realpath -- "$live")" ||
          $(realpath -- "$usb") == "$live_disk" ]]; then
        printf 'The installer media must be separate from the target.\n' >&2
    else
        sector=$(sudo blockdev --getss "$usb")
        mib=$((1048576 / sector))
        sudo sgdisk --clear \
            -n "1:$((4*mib)):$((8*mib-1))" -t 1:ef02 -c 1:BIOS-BOOT \
            -n "2:$((8*mib)):$((520*mib-1))" -t 2:ef00 -c 2:MINT-ESP \
            -n "3:$((520*mib)):0" -t 3:8300 -c 3:MINT-ROOT "$usb" &&
        sudo partprobe "$usb" &&
        sudo udevadm settle &&
        esp=$(lsblk -lnpo PATH,PARTN "$usb" | awk '$2 == 2 {print $1}') &&
        root=$(lsblk -lnpo PATH,PARTN "$usb" | awk '$2 == 3 {print $1}') &&
        [[ -b $esp && -b $root ]] &&
        sudo mkfs.fat -F 32 -n MINT-ESP "$esp" &&
        sudo mkfs.ext4 -L MINT-ROOT "$root"
    fi
fi
```

To reproduce the requested offsets instead, use `1*mib` to `3*mib-1` for partition 1, `3*mib` to `515*mib-1` for partition 2, and `515*mib` for the start of partition 3.

## Install with Ubiquity

1. Open **Install Linux Mint** from the live desktop. Leave optional update downloads and third-party driver installation disabled during setup. Update from the installed USB after its first successful boot.
2. Use **Something else**. The build exposes the manual layout so the prepared GPT remains in use.
3. Leave the first partition as **Reserved BIOS boot area**. In UEFI mode use the second as the **EFI System Partition**. In BIOS mode leave the existing FAT32 ESP intact. The USB bootloader helper finds and mounts it itself.
4. Choose **Ext4 journaling file system** for partition 3, enable formatting, and set its mount point to `/`. Select the whole Philips USB drive in **Device for boot loader installation**. The bootloader helper independently checks the mounted root, ESP and parent disk. It stops if they do not match.
5. Create your user and finish installation. Remove the installer medium after shutdown. Keep the Philips drive attached and choose it in your PC's one-time boot menu. The UEFI entry should use `EFI/BOOT/BOOTX64.EFI`. For BIOS, choose the USB's legacy entry. Re-enable the internal drive after the USB has passed both tests you intend to use.

In UEFI the helper writes the removable fallback loader with `--removable --no-nvram`. For BIOS it installs to the USB disk's MBR boot code and embeds the core image in the BIOS Boot partition. GRUB menus are generated with OS discovery disabled. The live ISO's bootloader and the installed USB's bootloader are built independently.

## Verify the installed USB

```bash
findmnt -nr -o SOURCE,FSTYPE,OPTIONS /
findmnt -nr -o SOURCE,FSTYPE,OPTIONS /boot/efi
for mountpoint in /tmp /var/tmp /var/log; do
    findmnt --mountpoint "$mountpoint"
done
sudo test -s /boot/efi/EFI/BOOT/BOOTX64.EFI && echo 'UEFI USB loader found'
sudo test -s /boot/grub/i386-pc/normal.mod && echo 'Legacy GRUB modules found'
swapon --show
zramctl
journalctl --disk-usage
```

Swap should list only `/dev/zram0`. Zram uses Zstandard and provisions up to half of RAM. Temp and log mounts grow on demand up to 768 MiB, 384 MiB and 128 MiB respectively. Logs and temp files disappear on reboot. The ext4 commit interval trades fewer write bursts for a longer exposure to an unclean power cut. Shut down before unplugging the drive. The controller still limits sustained and random I/O. Browser RAM caching leaves bookmarks, history and downloads persistent.

After a GRUB package upgrade, boot from this USB, verify that both `/` and `/boot/efi` point to partitions of this disk, and refresh both loaders from the same isolated setup used during installation. Run the following only after verifying the whole USB device in `lsblk`:

```bash
sudo grub-install --target=x86_64-efi --efi-directory=/boot/efi \
  --bootloader-id=MintKDE --removable --no-nvram --no-uefi-secure-boot --recheck
read -r -p 'Verified whole Philips USB block device: ' usb
sudo grub-install --target=i386-pc --recheck "$usb"
sudo update-grub
```

## Release checks on real or virtual hardware

Before relying on a build, boot the live ISO in UEFI and in BIOS, confirm the KDE dock and live sign-in, and complete a test install to an expendable USB target. Boot the installed drive in both modes and check the mounts and zram above. To test isolation, attach a disposable virtual NVMe disk with a FAT32 ESP to a VM. The installer should reject the topology before showing the storage screen. Remove the virtual NVMe to proceed with manual installation. Review the live `/var/log/installer/syslog` before rebooting if installation fails.

## Upstream references

- [Linux Mint 22.3 Cinnamon download and checksum](https://www.linuxmint.com/edition.php?id=326)
- [Verify a Linux Mint ISO](https://linuxmint-installation-guide.readthedocs.io/en/latest/verify.html)
- [Linux Mint's Ubiquity source](https://github.com/linuxmint/ubiquity)
- [KDE Aurorae window decoration format](https://develop.kde.org/docs/plasma/aurorae/)
- [GitHub Release asset limits](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
