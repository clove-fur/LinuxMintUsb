#!/usr/bin/env bash
set -Eeuo pipefail

apt-get -o Acquire::Retries=3 install -y --no-install-recommends systemd-zram-generator
install -Dm0644 configs/usb/journald-usb.conf /etc/systemd/journald.conf.d/usb.conf
install -Dm0644 configs/usb/zram-generator.conf /etc/systemd/zram-generator.conf
install -Dm0644 configs/usb/60-usb-scheduler.rules /etc/udev/rules.d/60-usb-scheduler.rules
install -Dm0644 configs/usb/firefox-policies.json /usr/lib/firefox/distribution/policies.json
install -Dm0644 configs/usb/fstab /usr/share/mintusb/fstab
install -Dm0644 configs/usb/log-tmpfiles.conf /usr/lib/tmpfiles.d/mintusb-log.conf
install -d /etc/initramfs-tools/conf.d
printf 'MODULES=most\n' > /etc/initramfs-tools/conf.d/mintusb-modules
printf 'RESUME=none\n' > /etc/initramfs-tools/conf.d/resume
for module in usb_storage uas xhci_pci ehci_pci ahci nvme; do
    if ! grep -Fxq "$module" /etc/initramfs-tools/modules; then
        printf '%s\n' "$module" >> /etc/initramfs-tools/modules
    fi
done
# Ubiquity's installed fstab is produced from actual verified UUIDs at bootloader time.
