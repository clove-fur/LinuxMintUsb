#!/usr/bin/env bash
set -Eeuo pipefail
export LC_ALL=C
umask 022

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$repo"
if (( EUID != 0 )); then
    echo 'Run this build as root on an amd64 Linux builder.' >&2
    exit 1
fi
if [[ $(uname -m) != x86_64 ]]; then
    echo 'An x86_64 Linux builder is required.' >&2
    exit 1
fi
if [[ ${1:-} != --private-mounts ]]; then
    exec unshare --mount --propagation private -- bash "$repo/build.sh" --private-mounts "$@"
fi
shift
(( $# == 0 )) || exit 2

source_name=linuxmint-22.3-cinnamon-64bit.iso
source_sha=a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4
mirror=${MINT_MIRROR:-https://mirrors.edge.kernel.org/linuxmint/stable/22.3}
image=${MINT_ISO:-$repo/.cache/$source_name}
out=$repo/dist/linuxmint-22.3-kde-usb-amd64.iso
jobs=${BUILD_JOBS:-$(nproc)}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || exit 2
if (( jobs > 8 )); then jobs=8; fi
for command in curl xorriso unsquashfs mksquashfs mount umount chroot python3 sha256sum flock; do
    command -v "$command" >/dev/null || { echo "Missing command: $command" >&2; exit 1; }
done
mkdir -p "$repo/.cache" "$repo/dist"
exec 9>"$repo/.cache/build.lock"
flock -n 9 || { echo 'A build is already running.' >&2; exit 1; }
work=$(mktemp -d "$repo/.cache/build.XXXXXXXX")
mounts=()
cleanup() {
    local status=$? i
    trap - EXIT
    for ((i=${#mounts[@]}-1; i>=0; i--)); do
        if ! umount "${mounts[i]}"; then
            echo "Cleanup stopped at ${mounts[i]}. Work retained at $work." >&2
            exit 1
        fi
    done
    rm -rf -- "$work"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
verify_source() {
    [[ $(sha256sum -- "$1" | cut -d ' ' -f1) == "$source_sha" ]] || {
        echo "Official Mint 22.3 Cinnamon ISO checksum mismatch: $1" >&2
        return 1
    }
}
if [[ ! -f $image && -z ${MINT_ISO:-} ]]; then
    curl -fL --retry 4 --connect-timeout 20 --proto '=https' --proto-redir '=https' \
        "$mirror/$source_name" -o "$work/upstream.iso"
    verify_source "$work/upstream.iso"
    mv -- "$work/upstream.iso" "$image"
else
    verify_source "$image"
fi
image=$(realpath -- "$image")

iso=$work/iso
root=$work/root
mkdir "$iso"
xorriso -abort_on FAILURE -osirrox on -indev "$image" \
    -extract /casper "$iso/casper" -extract /md5sum.txt "$iso/md5sum.txt" \
    -extract /boot/grub/grub.cfg "$iso/boot/grub/grub.cfg" \
    -extract /isolinux/live.cfg "$iso/isolinux/live.cfg"
casper=$iso/casper
chmod u+w "$casper" "$iso/md5sum.txt" "$casper/filesystem.manifest-remove"
mv "$casper/filesystem.manifest" "$work/upstream.manifest"
unsquashfs -processors "$jobs" -d "$root" "$casper/filesystem.squashfs"
rm "$casper/filesystem.squashfs"

# Limit the build chroot's device access to basic character devices.
mkdir -p "$root"/{proc,dev,run}
mount -t proc -o nosuid,nodev,noexec proc "$root/proc"
mounts+=("$root/proc")
mount -t tmpfs -o mode=0755,nosuid tmpfs "$root/dev"
mounts+=("$root/dev")
for device in null zero random urandom tty; do
    touch "$root/dev/$device"
    mount --bind "/dev/$device" "$root/dev/$device"
    mounts+=("$root/dev/$device")
done
ln -s /proc/self/fd "$root/dev/fd"
ln -s /proc/self/fd/0 "$root/dev/stdin"
ln -s /proc/self/fd/1 "$root/dev/stdout"
ln -s /proc/self/fd/2 "$root/dev/stderr"
mkdir "$root/dev/pts" "$root/dev/shm"
mount -t devpts -o newinstance,ptmxmode=0666,mode=0620 devpts "$root/dev/pts"
mounts+=("$root/dev/pts")
ln -s pts/ptmx "$root/dev/ptmx"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$root/dev/shm"
mounts+=("$root/dev/shm")
mount -t tmpfs -o mode=0755,nosuid,nodev tmpfs "$root/run"
mounts+=("$root/run")

if [[ -e $root/etc/resolv.conf || -L $root/etc/resolv.conf ]]; then
    mv "$root/etc/resolv.conf" "$work/resolv.conf"
fi
cp -L /etc/resolv.conf "$root/etc/resolv.conf"
if [[ -e $root/usr/sbin/policy-rc.d || -L $root/usr/sbin/policy-rc.d ]]; then
    mv "$root/usr/sbin/policy-rc.d" "$work/policy-rc.d"
fi
printf '#!/bin/sh\nexit 101\n' > "$root/usr/sbin/policy-rc.d"
chmod 0755 "$root/usr/sbin/policy-rc.d"
mkdir "$root/mintusb-build"
cp -a scripts configs "$root/mintusb-build/"
# This program is expanded by Bash inside the chroot.
# shellcheck disable=SC2016
chroot "$root" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C \
    DEBIAN_FRONTEND=noninteractive APT_CONFIG=/mintusb-build/configs/ubuntu-build.conf bash -Eeuo pipefail -c '
        cd /mintusb-build
        for module in scripts/0[1-4]-*.sh; do
            printf "\n== %s ==\n" "$module"
            bash "$module"
        done
        for kernel in /boot/vmlinuz-*; do
            version=${kernel#/boot/vmlinuz-}
            mkinitramfs -o "/boot/initrd.img-$version.mintusb" "$version"
            mv -f "/boot/initrd.img-$version.mintusb" "/boot/initrd.img-$version"
        done
        apt-get clean
        find /var/lib/apt/lists -maxdepth 1 -type f ! -name lock -delete
    '
rm -rf "$root/mintusb-build"
for item in etc/resolv.conf usr/sbin/policy-rc.d; do
    rm -f "$root/$item"
    if [[ -e $work/${item##*/} || -L $work/${item##*/} ]]; then
        mv "$work/${item##*/}" "$root/$item"
    fi
done
for ((i=${#mounts[@]}-1; i>=0; i--)); do
    umount "${mounts[i]}"
    unset 'mounts[i]'
done

# Mint's standard image has one live kernel. Keep the kernel and initrd in sync.
mapfile -t kernels < <(find "$root/boot" -maxdepth 1 -type f -name 'vmlinuz-*' -printf '%f\n')
(( ${#kernels[@]} == 1 )) || { echo 'Expected one installed live kernel.' >&2; exit 1; }
kernel=${kernels[0]#vmlinuz-}
chmod u+w "$casper/vmlinuz" "$casper/initrd.lz" "$casper/filesystem.size"
install -m 0644 "$root/boot/vmlinuz-$kernel" "$casper/vmlinuz"
install -m 0644 "$root/boot/initrd.img-$kernel" "$casper/initrd.lz"
# dpkg-query expands its own package fields.
# shellcheck disable=SC2016
chroot "$root" dpkg-query -W -f='${db:Status-Status}\t${Package}\t${Version}\n' |
    awk '$1 == "installed" {print $2, $3}' | sort -u > "$casper/filesystem.manifest"

# Preserve upstream's live-only package policy, including architecture-qualified entries.
python3 "$repo/scripts/iso-metadata.py" manifest "$casper" "$work/upstream.manifest"
du -sx --block-size=1 "$root" | cut -f1 > "$casper/filesystem.size"
mksquashfs "$root" "$casper/filesystem.squashfs" -noappend -comp zstd \
    -Xcompression-level 19 -b 1M -processors "$jobs"
python3 "$repo/scripts/iso-metadata.py" boot-menus "$iso"
python3 "$repo/scripts/iso-metadata.py" checksums "$iso"

mapfile -d '' -t updates < <(find "$casper" -maxdepth 1 -type f \
    \( -name 'filesystem.*' -o -name vmlinuz -o -name initrd.lz \) -print0 | sort -z)
changes=()
for file in "${updates[@]}"; do
    changes+=(-map "$file" "/casper/${file##*/}")
done
xorriso -abort_on FAILURE -indev "$image" -outdev "$work/output.iso" \
    "${changes[@]}" -map "$iso/md5sum.txt" /md5sum.txt \
    -map "$iso/boot/grub/grub.cfg" /boot/grub/grub.cfg \
    -map "$iso/isolinux/live.cfg" /isolinux/live.cfg -boot_image any replay -commit
xorriso -abort_on FAILURE -indev "$work/output.iso" -report_el_torito plain -report_system_area plain \
    > "$work/boot-report"
cat "$work/boot-report"
grep -Eq '^El Torito boot img *:.*BIOS.* y ' "$work/boot-report"
grep -Eq '^El Torito boot img *:.*UEFI.* y ' "$work/boot-report"
grep -Eq '^System area summary:.*(MBR|isohybrid)' "$work/boot-report"
grep -Eq '^System area summary:.*GPT' "$work/boot-report"

mv -f "$work/output.iso" "$out"
(
    cd "$(dirname "$out")"
    sha256sum "${out##*/}" > "$work/output.sha256"
)
mv -f "$work/output.sha256" "$out.sha256"
chown "${SUDO_UID:-0}:${SUDO_GID:-0}" "$out" "$out.sha256"
printf '\nBuilt %s\n' "$out"
