# phantom-droidloom

Keymap-friendly touch mapping for **droidloom**, built on [Phantom](https://github.com/oliviermugishak/phantom).

Phantom already injects touches into a droidloom cell (the injection path is
`app_process` + `InputManager.injectInputEvent`, which works unchanged). What it
does not have is a

* a container abstraction: upstream hard-codes `waydroid shell` and `waydroid status`
* an editing model you can drive without reading JSON

This repository adds both, and keeps the running daemon on stock Phantom so
existing tools (`phantom status`, `phantom audit`, the daemon itself) keep working.

## What it does

* **droidloom first.** The cell is reached over `adb`; the in-container touch
  server is reached through `adb forward` because the cell network only admits
  adb. The server is started detached (`setsid nohup`) because anything started
  through `adb shell` dies with that shell.
* **Simplified profile schema.** Three control kinds (`tap`, `joystick`, `look`,
  plus `skill`) instead of upstream's nine, with no layers, macros or wheels.
  A translator turns it into a stock upstream profile, so the daemon is
  unchanged.
* **Overlay editor.** A transparent full screen overlay on top of the running
  game: click to place a control, press a key to bind it, and one side panel
  shows only what is selected.

## Install

```bash
git clone https://github.com/<you>/phantom-droidloom
cd phantom-droidloom
cargo build --release
install -m755 target/release/phantom-droidloom ~/.local/bin/
install -m755 target/release/phantom-droidloom-editor ~/.local/bin/
```

The touch server jar still comes from Phantom:

```bash
install -Dm755 phantom-server.jar ~/.local/share/phantom-droidloom/phantom-server.jar
```

## Use

```bash
# is the container up and can we reach the touch server?
phantom-droidloom doctor

# launch a game and open the editor on it
phantom-droidloom quickstart --package com.chillyroom.knight.m4399

# audit a profile (out of range, missing bindings, key conflicts)
phantom-droidloom check --profile my-game

# turn the editor profile into a stock phantom profile the daemon can load
phantom-droidloom export --profile my-game
```

## Configuration

`~/.config/phantom-droidloom/config.toml`:

```toml
[container]
# "droidloom", "waydroid", or unset to auto-detect
kind = "droidloom"

[droidloom]
# adb serial of the cell; empty means auto-detect from `adb devices`
serial = "10.177.0.2:5555"
# host port forwarded to the container touch server
host_port = 27183

[android]
server_jar = "/home/you/.local/share/phantom-droidloom/phantom-server.jar"
server_class = "com.phantom.server.PhantomServer"
```

## Layout

```
crates/phantom-droidloom-core      container backends + simplified schema
crates/phantom-droidloom-cli       doctor / quickstart / export / check / calibrate
qt/                               the Qt 6 overlay editor
```

## Credits and licence

* Phantom by Olivier Mugisha K, MIT. This repository is MIT as well and vendors
  the Phantom core crate; see `crates/phantom-droidloom-core/`.
* The editing model follows the interaction pattern of
  [key2touch](https://github.com/shorin-kiwata/key2touch) (GPL-3.0). Only the
  interaction design was taken; no key2touch code was copied.

## The editor

`phantom-droidloom-editor` is a Qt 6 overlay, not GTK. KDE Plasma draws its
own window shadows and decorations through GTK, and a translucent GTK window
fights the compositor; a Qt window with `WA_TranslucentBackground` is what
Plasma expects. The overlay is frameless and transparent, so the running game
shows through and the controls draw on top of it.

The interface is bilingual. Press the language button in the tool bar, or set
`PHANTOM_LANG=zh` / `PHANTOM_LANG=en`.

It is two windows, like key2touch:

- **the main window** picks the profile (new / duplicate / rename / delete),
  shows how many controls the profile has, switches mapping on and off,
  toggles capture, and shows the display it applies to
- **the overlay editor** is where you place and bind controls
- **a tray icon** keeps mapping running when you close the main window; quit
  from its menu

The editor interaction is the one key2touch users know:

- click the canvas to place a control, and it starts binding immediately
- click an existing control to rebind it; drag it to move it, following the
  pointer from where you grabbed it
- scroll over a control to resize it, proportionally
- right click a control to delete it
- press Esc to leave a pending binding; a half-built control is rolled back
- one panel on the right appears only when a control is selected, and moves
  to the side away from the control

## Known droidloom constraints

Two things about droidloom shape this fork:

* **The container touch server is started over adb.** droidloom's adbd tears
  down the process group when the shell exits, so the server must be detached
  (`setsid nohup`) and something has to restart it when it dies.
  `scripts/phantom-server-watchdog.sh` does that; it checks the *container*
  port rather than the host port, because the server accepts one client at a
  time and a host-side probe would occupy that slot.
* **The adb forward tunnel is not permanent.** The injector therefore
  reconnects on a failed write, rebuilding the tunnel through the container
  adapter before reopening the socket.

## Verified on this host

* `phantom-droidloom doctor` reports `container: droidloom`, `screen: 1920x1080`,
  `touch server: true`.
* The daemon receives a key press, the engine turns it into a touch command and
  the injector writes it to the container. The daemon trace shows the whole
  path: `engine processed input event=KeyPress(K) commands=[TouchDown { slot: 0,
  x: 0.125, y: 0.0556 }]` followed by `injecting android touch batch`.
* Android touch coordinates equal host window pixels on this setup, so the
  editor places points in the same space the daemon injects into.
