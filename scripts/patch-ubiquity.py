#!/usr/bin/env python3
"""Apply checked changes to the exact Mint 22.3 Ubiquity/partman entry points."""

import ast
from pathlib import Path
import sys
import textwrap

base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/")
helper = "/usr/lib/mintusb/storage.py"


def replace(path, needle, replacement):
    file = base / path
    old = file.read_text()
    if old.count(needle) != 1:
        raise SystemExit(f"{file}: expected one occurrence of {needle!r}")
    content = old.replace(needle, replacement)
    if path.endswith(".py") or path.endswith("/ubiquity"):
        compile(content, str(file), "exec")
    file.write_text(content)


entry = "usr/lib/ubiquity/bin/ubiquity"
replace(
    entry, "    acquire_lock()\n",
    f"""    if oem_config or options.automatic or (options.only and not options.greeter):
        raise SystemExit("Start the interactive installer from the LinuxMintUsb live desktop.")
    if not options.query:
        check = subprocess.run([{helper!r}, "preflight"], text=True, capture_output=True)
        if check.returncode:
            message = check.stderr.strip()
            print(message, file=sys.stderr)
            if os.environ.get("DISPLAY"):
                subprocess.run(["zenity", "--error", "--title=LinuxMintUsb", "--text=" + message], check=False)
            raise SystemExit(check.returncode)

    acquire_lock()
""",
)

partman = "usr/lib/ubiquity/plugins/ubi-partman.py"
replace(partman, "/usr/share/ubiquity/activate-dmraid && /bin/partman",
        f"{helper} topology && /bin/partman")
replace(partman, "        options['manual'] = PartitioningOption(title, desc)\n",
        "        options['manual'] = PartitioningOption(title, desc)\n"
        "        self.extra_options.clear()\n")
replace(partman, "                    partition['method_choices'].append(use)\n",
        "                    if use[0] not in {'swap', 'crypto', 'zfs'}:\n"
        "                        partition['method_choices'].append(use)\n")

plugin = base / "usr/share/ubiquity/plugininstall.py"
source = plugin.read_text()
matches = [
    function for function in ast.walk(ast.parse(source))
    if isinstance(function, ast.FunctionDef) and function.name == "configure_bootloader"
]
if len(matches) != 1:
    raise SystemExit(f"{plugin}: expected exactly one configure_bootloader")
lines = source.splitlines(keepends=True)
function = matches[0]
original = "".join(lines[function.lineno - 1:function.end_lineno])
if "grubinstaller.GrubInstaller" not in original:
    raise SystemExit(f"{plugin}: stock grub-installer call is missing")
replacement = f"""\
def configure_bootloader(self):
    try:
        subprocess.run([{helper!r}, "install", self.target], check=True,
                       preexec_fn=install_misc.debconf_disconnect)
    except subprocess.CalledProcessError as error:
        raise install_misc.InstallStepError(
            "LinuxMintUsb bootloader installation failed. See /var/log/installer/syslog."
        ) from error"""
replace("usr/share/ubiquity/plugininstall.py", original, textwrap.indent(replacement, " " * 4))
replace("usr/share/ubiquity/plugininstall.py", "        self.copy_mok()\n", "")
