#!/usr/bin/env bash
set -Eeuo pipefail

mint=(mintupdate mintinstall mintdrivers mintstick mintsystem timeshift)
desktop=(
    plasma-desktop plasma-workspace kwin-x11 sddm sddm-theme-breeze
    konsole dolphin kate kwin-addons qt5-style-kvantum qt5-style-kvantum-themes
    breeze breeze-icon-theme systemsettings kscreen plasma-nm plasma-pa powerdevil kde-cli-tools
    polkit-kde-agent-1 xdg-desktop-portal-kde
)
apt_get() {
    apt-get -o Acquire::Retries=3 "$@"
}
installed() {
    [[ $(dpkg-query -W -f='${db:Status-Status}' "$1" 2>/dev/null) == installed ]]
}

apt_get update
printf 'sddm shared/default-x-display-manager select sddm\n' | debconf-set-selections
apt_get install -y --no-install-recommends "${desktop[@]}"
mapfile -t old_desktop < <(
    dpkg-query -W -f='${db:Status-Status}\t${Package}\n' |
        awk '$1 == "installed" && $2 ~ /^(cinnamon|nemo|mint-meta-cinnamon$|lightdm($|-settings$)|slick-greeter$|muffin|cjs$)/ {print $2}'
)
protected=("${mint[@]}" "${desktop[@]}" ubiquity ubiquity-frontend-gtk casper)
apt-mark manual "${protected[@]}"
if (( ${#old_desktop[@]} )); then
    simulation=$(apt_get -s purge "${old_desktop[@]}")
    for package in "${protected[@]}"; do
        if awk -v package="$package" '
            $1 ~ /^(Remv|Purg)$/ { sub(/:.*/, "", $2); if ($2 == package) found=1 }
            END { exit !found }
        ' <<< "$simulation"; then
            echo "Desktop replacement would remove required package: $package" >&2
            exit 1
        fi
    done
    apt_get purge -y "${old_desktop[@]}"
fi
for package in "${protected[@]}"; do
    installed "$package" || { echo "Missing required package: $package" >&2; exit 1; }
done
install -d /etc/X11 /etc/systemd/system
printf '/usr/bin/sddm\n' > /etc/X11/default-display-manager
ln -sfn /lib/systemd/system/sddm.service /etc/systemd/system/display-manager.service
systemctl set-default graphical.target
