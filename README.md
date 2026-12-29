# A16 Keylight

**Dim the keyboard below the lowest factory setting on the ASUS Zenbook A16 (UX3607OA) running Linux.**

On my Zenbook A16, even the lowest keyboard backlight setting was too bright
at night. Linux offered four choices, including off. I wanted to keep using
the keyboard shortcut and make just the first step dimmer.

A16 Keylight lets you pick a raw value between **1 and 85** for that step.
I use **5** on my laptop. These are controller units, not percentages.

| Keyboard step | What happens |
| --- | --- |
| 0 | Off |
| 1 | Your chosen value, up to the original 85 |
| 2 | Factory medium |
| 3 | Factory high |

Installing or changing a value selects step 1. After that you can cycle
through all four steps as usual. The service reapplies the dim setting after
boot and wake when step 1 is selected.

[Magyar útmutató](README.hu.md)

## Before you install

**Experimental, specific to the UX3607OA.** This is an independent project.
It sends commands directly to the embedded controller over I²C as root.
Unexpected behavior, including a system freeze, is possible. Save your work
first. Do not bypass the hardware checks or run a second controller utility.
The kernel driver can access the controller between transfers.

The original local service ran on an ASUS Zenbook A16 with Omarchy on ARM64.
The public version adds stricter hardware checks, separate service names and
an English CLI. Its read-only check was run on that laptop. Controller writes
and installation in this version have only been tested with simulated devices.

Requirements include Linux with the `asus-glymur-ec` driver, the UX3607OA
device tree, `asus::kbd_backlight` with a maximum of 3, `i2c-dev`, Python 3.9+
and systemd. The installer expects the standard Omarchy paths under
`/usr/bin`. No Python packages are needed.

## Check compatibility

```sh
git clone https://github.com/banhiday/zenbook-a16-keyboard-dimmer.git
cd zenbook-a16-keyboard-dimmer
python3 -I keylight.py check
```

This checks identification files and reports the keyboard step. It does
not open the I²C bus, send controller commands, start a service or need sudo.
A missing bus node can mean the `i2c-dev` module is not loaded. The installer
will attempt to load it. If the check reports a legacy `billentyufeny`
service, keep using that installation or remove it first using its original
uninstaller. Installing both is blocked.

## Install and adjust

Review [keylight.py](keylight.py) before running it with elevated privileges.
Start at 20, then try a lower number if needed.

```sh
sudo /usr/bin/python3 -I keylight.py install 20
sudo /usr/local/bin/a16-keylight 5
```

The installer creates these files and enables two system services.

- `/usr/local/bin/a16-keylight`
- `/etc/a16-keylight.conf`
- `/etc/systemd/system/a16-keylight.service`
- `/etc/systemd/system/a16-keylight-wake.service`

The main service observes writes to the keyboard brightness attribute and
checks the current step every five seconds as a fallback. It waits briefly
for the stock driver to settle. The wake service restarts the watcher after
sleep. The normal Linux brightness indicator still shows step 1.

## Troubleshooting and removal

```sh
systemctl status a16-keylight.service
journalctl -b -u a16-keylight.service
sudo /usr/local/bin/a16-keylight uninstall
```

Removal stops and disables both services, removes the four files and requests
stock brightness again if step 1 is active and the hardware still matches.
If installation failed partway through, inspect the paths above before
retrying. The installer refuses to overwrite an existing installation.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The tests use temporary files and mocked devices. They check model and driver
identification, the command sequence, controller failures, the restriction to
step 1, and installation and removal. They do not require root or hardware.
