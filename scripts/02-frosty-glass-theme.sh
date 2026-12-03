#!/usr/bin/env bash
set -Eeuo pipefail

cp -a configs/skel/. /etc/skel/
install -d /usr/share/aurorae/themes/FrostyGlass
install -m0644 configs/aurorae/FrostyGlass/* /usr/share/aurorae/themes/FrostyGlass/
install -Dm0644 configs/sddm/20-frosty-glass.conf /etc/sddm.conf.d/20-frosty-glass.conf
install -Dm0644 configs/sddm/background.svg /usr/share/backgrounds/frosty-glass.svg
install -Dm0644 configs/sddm/theme.conf.user /usr/share/sddm/themes/breeze/theme.conf.user
install -Dm0755 configs/sddm/casper-sddm /usr/share/initramfs-tools/scripts/casper-bottom/99mintusb-sddm

# Reuse Kvantum's maintained dark SVG widget artwork with this theme's opacity settings.
stock=/usr/share/Kvantum/KvArcDark
test -s "$stock/KvArcDark.svg"
test -s "$stock/KvArcDark.kvconfig"
install -Dm0644 "$stock/KvArcDark.svg" /usr/share/Kvantum/FrostyGlass/FrostyGlass.svg
python3 - "$stock/KvArcDark.kvconfig" configs/FrostyGlass.kvconfig <<'PY'
import configparser
import sys
from pathlib import Path

style = configparser.ConfigParser(interpolation=None, strict=False)
style.optionxform = str
style.read(sys.argv[1:])
with Path("/usr/share/Kvantum/FrostyGlass/FrostyGlass.kvconfig").open("w") as stream:
    style.write(stream, space_around_delimiters=False)
PY
test -f /usr/share/xsessions/plasma.desktop
