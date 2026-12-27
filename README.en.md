# WiiM Pilot

[Wersja polska](README.md)

**Control your WiiM amplifier with your regular LG TV remote.** The volume buttons on the remote
change the WiiM volume, so you don't need a second remote or your phone. It also works when the
two are connected with an optical cable.

![The WiiM Pilot panel on the TV](docs/panel-en.png)

## What it does

- **WiiM volume and mute** from the LG remote, with a thin volume bar at the top of the screen.
- **Automatic source:** when the TV turns on, the WiiM switches to its sound by itself.
- **Your own buttons:** for example, red for Bluetooth and Netflix for the HDMI input.
- **Bedtime radio:** one button plays a station saved in the WiiM and turns off the TV
  (new, not yet tested on a TV).
- **A volume limit,** so nobody turns it up too far by accident.

## What you need

- A **rooted** LG TV with the **Homebrew Channel** app. Check whether your model can be rooted at
  [cani.rootmy.tv](https://cani.rootmy.tv).
- A WiiM device on the same home network as the TV.
- A computer with Linux, or Windows with WSL, for the installation only.

The app has been tested on an LG OLED B1 (webOS 6) with a WiiM Amp. Other models may work, but
nobody has confirmed it yet.

## Installation

1. **Allow access to the TV.** Open the settings in Homebrew Channel, turn on **SSH Server** and
   restart the TV.
2. **Find the TV's IP address** in its network settings, for example `192.168.1.10`.
3. **Download WiiM Pilot** to your computer: click **Code → Download ZIP** at the top of this page
   and unpack the file.
4. **Install it.** Open a terminal in the unpacked folder and enter this with your TV's address:

   ```sh
   ./deploy-app.sh 192.168.1.10
   ```

   You will be asked for the TV password a few times. After rooting it is usually `alpine`.

The installer's messages are in Polish. **Gotowe** means it is done, and the **WiiM Pilot** icon
appears on the TV. **INSTALACJA NIEUDANA** means the installation failed.

## First run

1. Open **WiiM Pilot** on the TV.
2. Press **Detect** next to the WiiM address.
3. Under "When the TV turns on", choose how the WiiM is connected to the TV, for example
   **Optical**.
4. Press **Turn on control** and try the volume buttons and the arrows on the remote.
5. If everything works, choose **Yes, keep it on** within 25 seconds.

Without confirmation, control turns itself off, so you cannot lock yourself out of the TV.
After that the app works in the background and starts with the TV. You don't need to open it.

## Changing what a button does

Select a button on the picture of the remote, then choose what it should do. Buttons that control
the WiiM are highlighted in yellow. **Restore its TV function** undoes the change.

Power, Home, Back, OK and the arrows cannot be changed, so you can always operate the TV.

## If something doesn't work

| Problem | What to do |
| --- | --- |
| The volume doesn't change | Open WiiM Pilot. The top of the screen shows what is wrong. |
| "WiiM is not responding" | Check that the WiiM is on, then press **Detect**. Your router may have changed its address. |
| No sound from the TV | Check that the TV and the WiiM are set to the same connection. With an optical cable, set the TV's digital sound output to **PCM**. |
| "No access to the TV" | Open Homebrew Channel and check in its settings that root is working. |
| The volume bar gets in the way | Turn off **On-screen messages**. |
| You want the remote to work as before | Press **Turn off control**. |

## Updating and removing

**Updating:** download the new version, install it the same way as the first time, then press
**Update** in the panel.

**Removing:** press **Turn off control** in the panel first, then delete the app from the TV menu.
A few inactive files stay behind; [here is how to remove everything](docs/TECHNICAL.md#commands-on-the-tv).

## More

How it works, commands and development: [technical details](docs/TECHNICAL.md).

This is an independent project, not affiliated with LG or WiiM. License: [MIT](LICENSE).
