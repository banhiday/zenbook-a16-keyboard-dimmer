import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

import keylight as k


class KeyboardTests(unittest.TestCase):
    def test_allowed_values(self):
        for value in range(1, 86):
            self.assertEqual(k.parse(str(value) + "\n"), value)
        for text in ("", "0", "86", "０", "1.5", "-1", "5\n6", "9" * 8000):
            with self.assertRaises(SystemExit):
                k.parse(text)

    def test_invalid_level_cannot_enable_controller(self):
        bus = Mock()
        for value in (0, 86, True, 2.5):
            with self.assertRaises(ValueError):
                k.set_level(bus, value)
        bus.xfer.assert_not_called()

    def test_only_first_step(self):
        bus = Mock()
        with patch.object(k, "led_level", side_effect=[0, 2, 3, 1]), patch.object(k, "set_level") as send:
            for _ in range(3):
                self.assertFalse(k.apply(bus, 5))
            send.assert_not_called()
            self.assertTrue(k.apply(bus, 5))
            send.assert_called_once_with(bus, 5)

    def test_recheck_before_retry(self):
        with patch.object(k, "led_level", side_effect=[1, 0]), patch.object(k.time, "sleep"), \
                patch.object(k, "set_level", side_effect=OSError("test")) as send:
            self.assertFalse(k.apply(None, 20))
            self.assertEqual(send.call_count, 1)

    def test_reject_other_commands(self):
        bus = Mock()
        for sub, value in [(0, 1), (k.SUB_LVL, 0), (k.SUB_LVL, 86), (k.SUB_EN, 3)]:
            with self.assertRaises(ValueError):
                k.command(bus, sub, value)
        bus.xfer.assert_not_called()

    def test_busy_controller(self):
        bus = Mock()
        bus.xfer.return_value = b"\x01"
        with patch.object(k.time, "sleep"), self.assertRaises(RuntimeError):
            k.set_level(bus, 5)
        self.assertEqual(bus.xfer.call_args_list, [call([[16, 196, 48], [17], 1])] * 5)

    def test_original_transfer_order(self):
        bus = Mock()
        bus.xfer.return_value = b"\x00"
        k.set_level(bus, 5)
        writes = [c.args[0] for c in bus.xfer.call_args_list if len(c.args[0]) == 2]
        self.assertEqual(writes, [[[16,196,reg], [17,value]] for reg,value in
                          [(49,129),(50,4),(48,1),(49,135),(50,5),(48,1)]])

    def test_incomplete_transfer(self):
        bus = k.Bus.__new__(k.Bus)
        bus.fd = -1
        with patch.object(k.fcntl, "ioctl", return_value=2), self.assertRaises(OSError):
            k.readb(bus, k.R_CMD)

    def test_non_target_laptop(self):
        with patch.object(k, "slurp", return_value="Another Asus"), patch.object(k, "Bus") as bus:
            with self.assertRaises(SystemExit):
                k.main(["check"])
            bus.assert_not_called()

    def test_bus_identification(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "9-0076"
            directory.mkdir()
            (directory / "driver").mkdir()
            def read(path):
                return {"model": "ASUS Zenbook A16 (UX3607OA)", "compatible": "asus,zenbook-a16-ux3607oa-ec",
                        "max_brightness": "3"}.get(os.path.basename(path), "")
            with patch.object(k, "slurp", side_effect=read), patch.object(k.glob,"glob") as matches, \
                    patch.object(k.os.path, "isfile", return_value=True):
                matches.return_value = [str(directory)] * 2
                with self.assertRaises(SystemExit):
                    k.find_bus()
                matches.return_value = [str(directory)]
                with self.assertRaises(SystemExit):
                    k.find_bus()
                with patch.object(k.os.path, "realpath", return_value="/test/asus-glymur-ec"):
                    self.assertEqual(k.find_bus(), "/dev/i2c-9")

    def test_legacy_conflict(self):
        with patch.object(k.os, "geteuid", return_value=0), patch.object(k.os.path,"exists",return_value=True), \
                patch.object(k,"install") as install:
            with self.assertRaises(SystemExit):
                k.main(["install", "5"])
            install.assert_not_called()

    def test_install_change_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = {name: str(Path(tmp) / name) for name in ("CONF","PROG","UNIT","WAKE","LED","LEGACY")}
            Path(paths["LED"]).write_text("0")
            with patch.multiple(k, **paths), patch.object(k,"find_bus",return_value=tmp), \
                    patch.object(k.os, "geteuid", return_value=0), patch.object(k.time,"sleep"), \
                    patch.object(k,"ctl") as ctl, patch.object(k,"Bus") as bus:
                k.main(["install","20"])
                self.assertEqual(Path(k.CONF).read_text(),"20\n")
                self.assertEqual(k.led_level(),1)
                self.assertTrue(os.access(k.PROG,os.X_OK))
                ctl.assert_any_call("enable", *k.SERVICES)
                with self.assertRaises(SystemExit):
                    k.main(["install","1"])
                k.main(["5"])
                self.assertEqual(Path(k.CONF).read_text(),"5\n")
                Path(k.LED).write_text("2")
                k.main(["uninstall"])
                self.assertEqual(k.led_level(),2)
                for path in (k.CONF,k.PROG,k.UNIT,k.WAKE):
                    self.assertFalse(os.path.exists(path))
                bus.assert_not_called()
