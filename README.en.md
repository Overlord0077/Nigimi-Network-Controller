<p align="center"><img src="docs/logo.png" width="132" alt=""></p>
<h1 align="center">NIGIMI</h1>
<p align="center"><b>One-click game mode for Windows.</b><br>
Press the circle and the network and CPU go to your game. Quit the game and everything is back as it was.</p>

<p align="center">
<a href="https://github.com/Overlord0077/Nigimi-Network-Controller/releases/download/v3.1.0-beta.2/Nigimi_Setup.exe"><img src="docs/en/download.png" width="410" alt="Download Nigimi 3.1, test version"></a><br>
<sub>Windows 10 and 11, 64-bit · free · <a href="README.md">Русский</a></sub>
</p>

<p align="center"><img src="docs/en/panel.webp" width="860" alt="Nigimi dashboard during a game"></p>

> Version 3.1 is a test version, now being tried on real computers. Found a bug? [Tell us about it](https://github.com/Overlord0077/Nigimi-Network-Controller/issues/new).

## What it does

**Game mode.** Starts with your game or with one button. The CPU keeps a high clock, background programs give the CPU, memory and disk to the game, Windows updates stop, and cloud and torrent clients wait offline until you finish.

**A strip over the game.** Game FPS and monitor FPS side by side, 1% lows, ping, GPU, CPU and memory. The mouse goes right through it, and Nigimi finds a free spot for each game. You can also set it up by hand and watch it change right on the screen. `Ctrl+Alt+M` moves it during the game.

**"Why it lags".** The game stuttered? Press `Ctrl+Alt+L`. Nigimi says what ran short: memory, video memory, disk, CPU or internet, and which program took it. After the game it shows the average FPS and the main cause of freezes.

**Profiles for GTA V and CS2.** See which graphics settings eat your FPS, lighten them with one button and bring them back with another. Only settings from the game's own menu change, and only while the game is closed.

**PC check-up.** A 144 Hz monitor running at 60, a single memory stick, an old driver, overheating, a full disk: Nigimi finds what holds games back and says where to start.

**Before and after.** Nigimi switches the mode four times while you play and compares FPS, drops and ping. If it makes no difference, it says so.

**Network per program.** See who is downloading right now. Cut any program off the internet, or cap its download and upload. Other programs keep their speed. The Connection tab shows where packets get lost: at home, at your provider or further away, and prepares a report for support.

**Tweaks you can undo.** Only settings of Windows itself, honestly described. Each switch shows the real state, and the previous value is kept so one button brings it back.

**Files.** Junk cleanup, a disk map with the biggest folders and files, and the size of every game. The map deletes only to the Recycle Bin and protects system files and games.

**Tools.** Restart stuck audio or the video driver, reset the network, pick a power plan, and switch startup programs off and back on with one click.

**DNS.** Compares six well-known servers and your current one, measured from your own computer. If sites stop opening after a change, the previous server comes back by itself.

**Tray and mini panel.** The icon by the clock changes colour: normal, game, limit, muted. The mini panel shows FPS, ping and load on top of other windows. In stealth mode there is no icon, and `Ctrl+Alt+N` opens the window.

<table>
<tr>
<td><img src="docs/en/game.webp" alt="Game mode"></td>
<td><img src="docs/en/lag.webp" alt="Why the game lags"></td>
</tr>
<tr>
<td><img src="docs/en/mini.webp" alt="In-game strip and mini panel"></td>
<td><img src="docs/en/profiles.webp" alt="GTA V and CS2 profiles"></td>
</tr>
<tr>
<td><img src="docs/en/check.webp" alt="PC check-up"></td>
<td><img src="docs/en/link.webp" alt="Where packets get lost"></td>
</tr>
<tr>
<td><img src="docs/en/network.webp" alt="Network per program"></td>
<td><img src="docs/en/files.webp" alt="Disk map"></td>
</tr>
<tr>
<td><img src="docs/en/tweaks.webp" alt="Tweaks"></td>
<td><img src="docs/en/themes.webp" alt="Five colour themes"></td>
</tr>
</table>

<sub>Numbers in the pictures are sample data. Five colour themes, five languages: English, Русский, Deutsch, 中文, العربية.</sub>

## Install

1. Download [`Nigimi_Setup.exe`](https://github.com/Overlord0077/Nigimi-Network-Controller/releases/download/v3.1.0-beta.2/Nigimi_Setup.exe) and run it. Python and everything else is inside. Older versions are removed for you.
2. If Windows shows a blue "Windows protected your PC" window, click "More info", then "Run anyway". It greets every program without a paid signature this way. If Smart App Control is on in Windows 11, unsigned programs may be blocked completely.
3. Nigimi opens and then lives in the tray, next to the clock. If you do not see the icon, it is behind the `^` arrow.

Administrator rights are needed to control the network, the power plan and Windows services.

When you uninstall Nigimi, it offers to put back every Windows setting it changed.

## What it does not do

- **No "zero ping" promises.** Data still has to travel to the server. Nigimi removes spikes caused by other programs filling your connection.
- **It stays out of the game.** It does not read game memory, change the game's own files or hook the picture. Profiles only edit the graphics settings file, the same one the game's menu writes. While a game runs, Nigimi does not open its folder.
- **No "+50 FPS" promises.** Graphics settings and free memory help the most, so there is a measurement next to them.
- **It does not turn off Windows security** or disable dozens of services for "+200 FPS".
- **It collects no data.** It goes online for new versions on GitHub, for ping and for the DNS test.

## Anti-cheats

Speed limits need the [WinDivert](https://github.com/basil00/WinDivert) driver. It is loaded only while at least one limit is on. Some anti-cheats and antiviruses may object to it. Muting and game mode with default settings work without it. If a game refuses to start, lift the limits.

## How it works

| What | With |
|---|---|
| Muting | Windows Filtering Platform. Rules live as long as the program does and vanish even after a crash |
| Speed limits | WinDivert and our own packet queue in a separate process |
| Speed per program | Windows kernel events (ETW), no driver |
| Frames in the game | [PresentMon](https://github.com/GameTechDev/PresentMon) |
| Interface | Python 3.13, Qt Quick and custom shaders |

GitHub tests every build on real Windows: limits on live downloads, tweaks and their undo, installing over the old version and uninstalling without leftovers. Results are in [Actions](https://github.com/Overlord0077/Nigimi-Network-Controller/actions).

Third-party parts and their licences are in [`licenses`](licenses).
