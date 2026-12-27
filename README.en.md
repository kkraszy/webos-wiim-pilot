# WiiM Pilot for webOS

[Wersja polska](README.md)

Lets the buttons of an LG TV remote control the volume and source of a WiiM Amp over its API,
with no HDMI ARC or CEC involved. The TV can then be connected to the WiiM with an optical cable.
It can also switch the WiiM to a chosen source whenever the TV turns on.

A button can be set to "play radio and turn off the TV" as well: it starts a WiiM preset (1–12),
waits until the radio is playing, and only then turns the TV off. If the radio does not start,
the TV stays on.

Target: a rooted LG OLED B1 (webOS 6.5.3) with Homebrew Channel. Other models are untested.
It runs on that TV; the "play radio and turn off the TV" action has not been checked there yet.

## Requirements

- a rooted LG TV with [Homebrew Channel](https://github.com/webosbrew/webos-homebrew-channel) and SSH access as `root`;
- Python 3 or 2.7 on the TV (the diagnostics below check for it);
- a WiiM on the same network, preferably with a reserved IP address;
- on the computer: `python3`, `tar`, `ssh`, `scp`, and `sshpass` if you want to pass the password in `TV_PASS`.

## First run

Replace `TV_IP` and `WIIM_IP` with your own addresses.

1. Run the diagnostics. They change and block nothing:

   ```sh
   scp -O daemon/wiim_pilot.py root@TV_IP:/tmp/
   ssh root@TV_IP 'python /tmp/wiim_pilot.py --probe WIIM_IP'
   ```

   The output is in Polish. It should list the remote `LGE M-RCU - Builtin [0]` and the output
   device `Builtin [2]` (`jest` means found, `BRAK` means missing), followed by the sound output,
   the TV state and the WiiM volume.
2. Install the app: `TV_PASS=... ./deploy-app.sh TV_IP`
3. Connect the optical cable and select optical sound output on the TV. If the WiiM stays silent,
   set the digital sound output format to PCM.
4. Open **WiiM Pilot**, press **Detect** next to the WiiM address (or enter it by hand), choose the source for when the TV turns on, and
   press **Turn on control**. You have 25 s to confirm with the remote that everything works.
   Without confirmation, control turns itself off.

If the app does not install, `deploy-app.sh` prints the TV's response. Control also works without
the app. On the TV, in a directory with the files copied from `daemon/`:

```sh
sh wiim-pilot save '{"lang":"en","wiim_ip":"WIIM_IP","auto_source":"optical","keys":{"115":"vol_up","114":"vol_down","113":"mute","398":"source:optical"}}'
sh wiim-pilot trial 60       # try it for 60 s, then it turns itself off
sh wiim-pilot enable         # keep it on, including after a restart
```

If the earlier `wiim-hdmi` script is running on the TV, the panel offers to turn it off.
Otherwise both would switch the source each time the TV turns on. Without the panel, use
`sh wiim-pilot old-disable`.

## How it works

The daemon (`daemon/wiim_pilot.py`, plain Python 3 or 2.7 with no dependencies) takes exclusive access to
the remote's input device with `EVIOCGRAB`. It turns assigned buttons into HTTPS commands and passes
everything else, including the pointer, back to the system through the remote's second input device.
The idea comes from [magic_mapper](https://github.com/andrewfraley/magic_mapper) (MIT).

[lginputhook](https://github.com/Simon34545/lginputhook) takes a different approach: it injects a
library into system processes and starts a shell for every press. Here, if the daemon dies, the
kernel releases the remote and it works normally again. Do not use both for the same buttons.

A thin bar at the top of the screen shows the volume. It is a separate small app (`osd/`) that
`deploy-app.sh` installs together with the panel. Without it you get a regular notification.

Safeguards:

- Power, Home, Back, OK and the arrows cannot be reassigned;
- a frozen daemon is killed after 10 s, and it is not restarted after 5 quick crashes in a row;
- volume buttons cannot go above the limit you set (60 by default), and holding one works for up to 10 s;
- commands older than 3 s are dropped, so nothing jumps when the network comes back.

The source is switched after the TV starts or wakes from standby (up to 10 attempts, 6 s apart),
but not after a screen saver or a restart of the daemon itself.

To turn the TV off, the daemon calls `tvpower/power/powerOff`. If the system rejects that, it sends
the power button signal. Neither has been tested on webOS 6.5.3 yet.

## Language

The panel and on-screen messages are available in English and Polish. The panel starts in Polish on
a TV set to Polish and in English for any other language. The **English / Polski** button at the top
changes it permanently. The texts are in `app/i18n.js` and in the `EN` dictionary in
`daemon/wiim_pilot.py`. The log and terminal messages are in Polish.

## Settings

The panel saves them to `/var/lib/wiim-pilot/config.json`, and the daemon picks up changes right away.
These can only be changed in the file:

| Field | Default | Meaning |
| --- | --- | --- |
| `ir` | `false` | also handle a regular infrared remote (`ir_device`) |
| `input_device` | `LGE M-RCU - Builtin [0]` | the remote's input device |
| `output_device` | `LGE M-RCU - Builtin [2]` | the device that buttons are passed back through |

## Troubleshooting

```sh
C=/var/lib/wiim-pilot/wiim-pilot
sh $C status      # current state
sh $C log         # last 60 log lines
sh $C probe       # diagnostics
sh $C disable     # turn off, including autostart
sh $C uninstall   # remove from the TV
```

Removing the app from the TV menu does not remove the daemon, so run `uninstall` first.

## Development

```sh
python3 -m unittest discover tests   # tests
python3 tests/preview.py             # the panel in a browser, with a fake remote and WiiM
./build-ipk.sh                       # build the package only
```

## License

[MIT](LICENSE)
