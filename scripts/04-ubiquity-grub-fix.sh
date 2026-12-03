#!/usr/bin/env bash
set -Eeuo pipefail

[[ $(dpkg-query -W -f='${Version}' ubiquity) == 24.04.3+mint19 ]]
# Keep the signed package dependencies needed by the live Ubiquity front end.
# Prevent grub-pc maintainer scripts from selecting an installation disk.
printf '%s\n' \
    'grub-pc grub-pc/install_devices multiselect' \
    'grub-pc grub-pc/install_devices_empty boolean true' \
    'grub-pc grub-pc/install_devices_disks_changed multiselect' | debconf-set-selections
apt-mark manual grub-common grub2-common grub-pc-bin grub-efi-amd64-bin

install -Dm0755 configs/ubiquity/storage.py /usr/lib/mintusb/storage.py
install -Dm0755 configs/ubiquity/partman-storage-check /lib/partman/commit.d/00mintusb-storage-check
test -x /lib/partman/finish.d/25create_swapfile
install -m0755 configs/ubiquity/no-swapfile /lib/partman/finish.d/25create_swapfile
test -x /usr/lib/ubiquity/compat/os-prober
install -m0755 configs/ubiquity/os-prober /usr/lib/ubiquity/compat/os-prober

sed -i '/^[[:space:]]*GRUB_DISABLE_OS_PROBER=/d' /etc/default/grub
printf '\nGRUB_DISABLE_OS_PROBER=true\n' >> /etc/default/grub
install -d /etc/default/grub.d
printf 'GRUB_DISABLE_OS_PROBER=true\n' > /etc/default/grub.d/99-mintusb.cfg
python3 scripts/patch-ubiquity.py
