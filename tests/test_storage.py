"""Regression tests for the storage checks. Tests never open a block device."""

import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "storage", Path(__file__).resolve().parents[1] / "configs/ubiquity/storage.py"
)
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)


def drive(path, bus, kind="disk", ro=False, **properties):
    return {"path": path, "tran": bus, "type": kind, "ro": ro, **properties}


def partition(index, kind, size, fs=None):
    return drive(
        f"/dev/sdb{index}", None, kind="part", partn=index,
        parttype=kind, size=size * storage.MIB, fstype=fs, mountpoints=[None],
    )


class StorageChecks(unittest.TestCase):
    def setUp(self):
        self.target = drive("/dev/sdb", "usb", pttype="gpt", children=[
            partition(1, storage.BIOS, 4),
            partition(2, storage.EFI, 512, "vfat"),
            partition(3, storage.LINUX, 54600, "ext4"),
        ])
        self.media = drive("/dev/sr0", "sata", kind="rom", ro=True)

    def simulate(self, *devices, source="/dev/sr0"):
        output = json.dumps({"blockdevices": [*devices]})
        return (
            patch.object(storage, "mount_source", return_value=source),
            patch.object(storage, "run", side_effect=[None, output]),
            patch.object(Path, "glob", return_value=[]),
        )

    def test_nvme_present_stops_before_changing_a_disk(self):
        media, command, efivars = self.simulate(
            self.media, self.target, drive("/dev/nvme0n1", "nvme")
        )
        with media, command as run, efivars:
            with self.assertRaisesRegex(RuntimeError, "one writable USB target"):
                storage.storage()
            self.assertEqual(run.call_count, 2)

    def test_optical_source_and_usb_target_pass(self):
        media, command, efivars = self.simulate(self.media, self.target)
        with media, command, efivars:
            storage.preflight()

    def test_loopback_source_fails(self):
        loop = drive("/dev/loop1", None, kind="loop", ro=True)
        media, command, efivars = self.simulate(loop, self.target, source="/dev/loop1")
        with media, command, efivars:
            with self.assertRaisesRegex(RuntimeError, "live installer device"):
                storage.storage()

    def test_wrong_esp_stops_before_mount_or_grub(self):
        with patch.object(storage, "storage", return_value=self.target),                 patch.object(storage, "mount_source", side_effect=[
                    "/dev/sdb3", None, "/dev/nvme0n1p1"
                ]), patch.object(storage, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "unexpected EFI partition"):
                storage.install(Path("/target"))
            run.assert_not_called()

    def test_rejects_disk_swap_layout(self):
        self.target["children"][2]["fstype"] = "swap"
        with self.assertRaisesRegex(RuntimeError, "ext4 root"):
            storage.layout(self.target)


if __name__ == "__main__":
    unittest.main()
