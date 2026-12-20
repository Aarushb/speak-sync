# SpeakSync

[![License: MPL 2.0](https://img.shields.io/badge/License-MPL_2.0-brightgreen.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![Platforms: Windows | macOS | Linux](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-2ea44f.svg)](#cross-platform-support)
[![Accessibility: Prism & Screen Readers](https://img.shields.io/badge/Accessibility-NVDA%20%7C%20JAWS%20%7C%20Narrator%20%7C%20VoiceOver%20%7C%20Orca-orange.svg)](#features)

**SpeakSync** is an accessible system tray and hidden overflow cloud synchronization monitor for blind and keyboard-first users. Inspired by Valiant8086's classic *Speak Dropbox* utility, it watches your cloud storage clients in the background and reports when files start syncing, while transfers are in progress, and the moment everything is up to date.

Modern Windows 10 and Windows 11 builds redesigned the notification area around XAML Islands and hidden overflow flyouts, breaking older tray scripts or forcing users to drag every cloud icon onto the main taskbar. SpeakSync queries both the visible taskbar tray and the closed "Show hidden icons" overflow window directly in the background without moving your mouse, simulating clicks, or stealing keyboard focus.

Beyond Dropbox, SpeakSync monitors **Google Drive**, **Microsoft OneDrive**, **Resilio Sync**, **iCloud Drive**, **Nextcloud**, **Syncthing**, **MEGAsync**, and any custom application in your system tray.

---

## Features

- **Background Visible & Hidden Overflow Monitoring**: Reads status tooltips from both the main taskbar tray and the closed hidden overflow flyout (`TopLevelWindowForOverflowXamlIsland` on Windows 11 22H2/23H2/24H2 and `NotifyIconOverflowWindow` on Windows 10) without opening the flyout or moving the cursor.
- **Multi-Source Cloud Presets & Custom Rules**: Ships with built-in matching rules for Dropbox, Google Drive, OneDrive, Resilio Sync, iCloud, Nextcloud, Syncthing, and MEGAsync. You can also scan your live system tray to add any running application in two keystrokes.
- **Direct Screen Reader Speech & Braille (Prism)**: Announces status transitions and on-demand slot queries directly through your active screen reader (NVDA, JAWS, Windows Narrator, ZDSR, VoiceOver, or Orca) with automatic SAPI / AVSpeech / Speech Dispatcher fallback via [Prism (`prismatoid`)](https://pypi.org/project/prismatoid/).
- **Three-Stage Sync Earcons**: Plays distinct spatial audio cues (`start.flac` when syncing or indexing begins, a gentle periodic `loopty.flac` pulse while transfers remain active, and `finish.flac` when all active sources return to idle).
- **Global Slot Hotkeys (`Alt+Shift+1` .. `9`)**: Query individual monitored sources from any application using the number row. A source's number is its row in the Monitored Sources list, so a hotkey always reaches the same app whether or not other apps are running. Use Move Up and Move Down to choose which source gets which number. Double-pressing a slot hotkey within 500 ms copies that source's exact status text to the clipboard.
- **Accessible System Tray Menu & Settings Dialog**: Right-click the SpeakSync tray icon (or press `Alt+Shift+M`) to inspect active sources, open a provider's local sync folder in your file manager, reorder sources, preview audio cues, or review the timestamped Sync Activity Log.

---

## Screenshots

![SpeakSync Manage Sources and Settings dialog open to the Monitored Sources tab, showing Slot 1 Dropbox in the Visible Tray, Slot 2 Google Drive in the Hidden Tray, Slot 3 OneDrive syncing 3 files in the Hidden Tray, and Slot 4 Resilio Sync in the Hidden Tray, along with check boxes to enable or disable each source, and buttons to add, edit, reorder, or remove sources.](docs/images/manage_sources_tab.png)

![SpeakSync Manage Sources and Settings dialog open to the Speech and Audio Cues tab, showing checkboxes for Prism screen reader speech announcements and Three-Stage Sync Earcon controls with a 2.6 second sustain loop interval and preview buttons for Start, Loop, and Finish cues.](docs/images/speech_audio_tab.png)

![SpeakSync Manage Sources and Settings dialog open to the Hotkeys and General tab, showing Alt+Shift selected as the global slot hotkey modifier, individual checkboxes to remap Ctrl, Alt, Shift, and Win modifiers while the number row 1-9 and 0 remain fixed, and fields for Alt+Shift+0 summary and Alt+Shift+M manage hotkeys.](docs/images/hotkeys_general_tab.png)

![Add Source from Detected System Tray Icons dialog listing live applications from both the Hidden Tray and Visible Tray, including pCloud Drive, Proton Drive, Dropbox, Google Drive, and Tailscale, with auto-populated display name and keyword fields.](docs/images/detect_tray_icons.png)

---

## Quick Start

### Prerequisites

- Python 3.11 or newer
- [`uv`](https://docs.astral.sh/uv/) (recommended for fast, isolated virtual environments)

### Installation

Clone the repository and create a local virtual environment inside the project directory:

```powershell
git clone https://github.com/Aarushb/speak-sync.git
cd speak-sync
uv venv .venv
uv pip install --python .venv\Scripts\python.exe -e .
```

On macOS or Linux:

```bash
uv venv .venv
uv pip install --python .venv/bin/python -e .
```

### Running SpeakSync

Launch the background tray monitor:

```powershell
.venv\Scripts\python.exe -m speak_sync
```

To open the **Manage Sources & Settings** window immediately on launch:

```powershell
.venv\Scripts\python.exe -m speak_sync --manage
```

### Command-Line Inspection Flags

You can also query your cloud sync status from a terminal or script without keeping the tray app open:

- **Speak and print a summary of all active cloud sources**:
  ```powershell
  .venv\Scripts\python.exe -m speak_sync --status
  ```
- **Query a specific source by its row number (1 through 9)**:
  ```powershell
  .venv\Scripts\python.exe -m speak_sync --slot 1
  ```
- **List every icon currently discovered in both the visible tray and hidden overflow**:
  ```powershell
  .venv\Scripts\python.exe -m speak_sync --list-tray
  ```
- **Print output without speaking aloud**:
  Add `--no-speak` to any one-shot flag (for example, `python -m speak_sync --status --no-speak`).

---

## Keyboard Shortcuts

All global hotkeys work from any application while SpeakSync is running in the background. You can remap any combination of modifier keys (`Alt`, `Shift`, `Ctrl`, `Win`) using the preset dropdown or the individual modifier checkboxes in the **Hotkeys & General** tab while the number row (`1` through `9` and `0`) remains fixed.

| Shortcut | Context | Action |
| :--- | :--- | :--- |
| `Alt+Shift+1` .. `Alt+Shift+9` | Global (Anywhere) | Speak the status of the source in row 1 through 9 of your source list |
| `Alt+Shift+1` .. `9` (Double-Press) | Global (Anywhere) | Copy the status text of the source in row 1 through 9 to the clipboard and announce confirmation |
| `Alt+Shift+0` | Global (Anywhere) | Speak a combined summary of all active monitored sources |
| `Alt+Shift+M` | Global (Anywhere) | Open the Manage Sources & Settings dialog |
| `F1` | Inside Any Dialog | Open the Keyboard Shortcuts Reference dialog |
| `Escape` | Inside Any Dialog | Cancel and close the active dialog |

---

## How It Works

```mermaid
flowchart LR
    subgraph OS["OS Tray & Telemetry Backends"]
        WinVisible["Visible Taskbar Tray\n(Shell_TrayWnd)"]
        WinOverflow["Hidden Overflow Island\n(TopLevelWindowForOverflowXamlIsland)"]
        LocalLogs["Local Sync Logs\n(DriveFS / OneDrive / Dropbox)"]
        NixMac["Linux SNI D-Bus &\nmacOS AXExtrasMenuBar"]
    end

    subgraph Core["SpeakSync Core Engine"]
        Dedup["Tooltip Normalizer &\nWin11 Prefix Deduplicator"]
        Matcher["Source Rule Matcher &\nSlot Assigner (row = slot)"]
        Classifier["Semantic SyncState Classifier\n(IDLE, SYNCING, INDEXING, ERROR)"]
        Diff["Transition Diff Engine &\nActivity Log Ring Buffer"]
    end

    subgraph Output["User Feedback & Controls"]
        Prism["Prism Screen Reader\nSpeech & Braille"]
        Audio["3-Stage Earcon Engine\n(start / loopty / finish.flac)"]
        Hotkeys["Global Slot Hotkeys\n(Alt+Shift+1..9, 0, M)"]
        TrayUI["Accessible wxPython\nTray Menu & Settings GUI"]
    end

    WinVisible --> Dedup
    WinOverflow --> Dedup
    LocalLogs --> Dedup
    NixMac --> Dedup
    Dedup --> Matcher
    Matcher --> Classifier
    Classifier --> Diff
    Diff --> Prism
    Diff --> Audio
    Diff --> TrayUI
    Hotkeys --> Matcher
    Hotkeys --> Prism
```

**Architecture walkthrough in plain text:**

1. **OS Tray & Telemetry Backends**: On each poll cycle, the platform backend collects live tray tooltips without disturbing window focus. On Windows 11 22H2+, it resolves the `Windows.UI.Input.InputSite.WindowClass` HWNDs inside both `Shell_TrayWnd` (the visible taskbar tray) and `TopLevelWindowForOverflowXamlIsland` (the hidden overflow flyout) and queries cached UI Automation elements in a single cross-process call. On Windows 10, it reads `NotifyIconOverflowWindow` via UIA and falls back to cross-process `ToolbarWindow32` memory inspection if the overflow flyout has not been opened since boot. When a cloud client such as Google Drive exposes only its application name in the hidden tray, a local telemetry adapter enriches the status from `%LOCALAPPDATA%\Google\DriveFS\Logs\drive_fs.txt`.
2. **Tooltip Normalizer & Prefix Deduplicator**: Windows 11 concatenates a tray icon's initial tooltip with its updated tooltip whenever an app modifies its status via `Shell_NotifyIcon(NIM_MODIFY)`. The normalizer strips duplicated multi-clause headers, cleans newline formatting, and optionally removes unread notification counts.
3. **Source Rule Matcher & Semantic Classifier**: Discovered icons are matched against your ordered source rules and given the slot of their row in the list (rows 1 through 9 have hotkeys). Each source's status text is classified into a semantic state (`IDLE`, `SYNCING`, `INDEXING`, `PAUSED`, `ERROR`, or `DISCONNECTED`).
4. **Transition Diff Engine & Output Services**: Meaningful state changes are recorded in the in-memory Activity Log and routed to **Prism** for screen reader speech and braille output, as well as the **Audio Cue Service**, which triggers `start.flac` on sync start, repeats `loopty.flac` at your configured interval while any source is transferring files, and plays `finish.flac` when all sources return to `Up to date`.

---

## Cross-Platform Support

- **Windows 10 & Windows 11 (21H2, 22H2, 23H2, 24H2+)**: Full background inspection of both the visible taskbar tray and the hidden overflow tray via `IUIAutomation` and `ToolbarWindow32` fallback, plus local DriveFS, OneDrive, and Dropbox folder/log enrichment.
- **Linux**: Queries `org.kde.StatusNotifierWatcher` and `org.freedesktop.StatusNotifierWatcher` over session D-Bus (`gdbus` / `busctl`) to read `Title` and `ToolTip` properties from background `StatusNotifierItem` services, supplemented by the official `~/.dropbox/command_socket` IPC interface.
- **macOS**: Reads every running app's `AXExtrasMenuBar` status items through the Accessibility API (PyObjC) without opening any menu. This needs Accessibility permission for SpeakSync in System Settings > Privacy & Security.

---

## Configuration

Settings are saved automatically in JSON format at:

- **Windows**: `%APPDATA%\speak_sync\config.json`
- **macOS**: `~/Library/Application Support/speak_sync/config.json`
- **Linux**: `~/.config/speak_sync/config.json`

You can edit every setting through the **Manage Sources & Settings** dialog (`Alt+Shift+M`) or pass a custom path via `--config path/to/config.json`.

---

## Fixing Wrong Status Announcements

If SpeakSync says the wrong thing for an app, for example "up to date" while it is still syncing, you can correct it yourself without waiting for an update. There are three ways, from easiest to most hands on. All of them are on the **Monitored Sources** tab of **Manage Sources & Settings** (`Alt+Shift+M`), for the source selected in the list.

**Learn Strings from App.** Make sure the app is idle and choose this button, then choose Start Learning. Make the app do some work, such as adding a file to its folder. SpeakSync watches the app's text and stops by itself when the app returns to its first status, or you can choose Done. It then lists the phrases it saw and guesses what each means. Change any guess, skip any you do not want, and choose Save Phrases. It works with any app and needs no typing.

**Edit Strings for Source.** If you already have the text, for example from NVDA's speech history, paste it in, pick what it means, and choose Clean Up Text. SpeakSync removes the extras: the app name and version, words like "button" and "2 of 2", the unread notifications message, file names, numbers and speeds. You see the result before anything is saved. The same dialog lists your own phrases and lets you remove them.

**Edit the files yourself.** Choose **Open Strings Folder** and create a file named after the source, such as `dropbox.json` or `google_drive.json`. The names are `dropbox`, `google_drive`, `onedrive`, `resilio_sync`, `icloud`, `nextcloud`, `syncthing` and `megasync`. For a custom source, use its id. Example:

```json
{
  "states": {
    "idle": ["all caught up"],
    "active": ["working on it"],
    "paused": ["on hold"]
  },
  "keywords": ["my sync app"]
}
```

The state names are `idle`, `active` (also written `syncing`), `indexing`, `paused`, `error` and `disconnected`. The optional `keywords` list adds more text that identifies the app's tray icon. A keyword that starts with `re:` is treated as a regular expression. Add `"replace": true` to ignore the built-in phrases for that app and use only yours.

Matching ignores capital letters, and it ignores anything inside quotes, because apps print file names in quotes. SpeakSync checks your file first, then the built-in file for that app, then a generic list. Changes made in the dialogs apply straight away.

**When SpeakSync cannot tell.** Some apps, such as Google Drive, only show their name in the tray, so there is nothing to read. SpeakSync then says "status unavailable" instead of guessing "up to date", and its own tray tooltip lists that source separately. It does not announce a source turning unavailable, but its hotkey reports it when you ask.

**Seeing what is going on.** Choose **Copy Diagnostics** to copy a report showing the exact text each tray icon gives SpeakSync and which phrase decided the state. Tooltips can contain account names or file names, so read it before sharing it. **Export Strings for Source** saves the combined phrases in use for the selected source. Files with mistakes are skipped, and the problem is listed in the diagnostics report.

---

## Installation & Releases

Pre-compiled standalone binaries for each release are available on the [Releases page](https://github.com/Aarushb/speak-sync/releases):

- **Windows Setup Installer (`SpeakSync-vX.Y.Z-windows-setup.exe`)**: Modern per-user installer that requires no administrator privileges and includes an option to automatically start SpeakSync when Windows starts.
- **Windows Portable ZIP (`SpeakSync-vX.Y.Z-windows-portable.zip`)**: Fully self-contained portable folder containing `speaksync.exe`, bundled earcons, and `CHANGELOG.txt`. Extract anywhere and launch immediately.
- **macOS Installer DMG & Portable ZIP (`SpeakSync-vX.Y.Z-macos-installer.dmg` / `-macos-portable.zip`)**: Standalone `SpeakSync.app` for macOS 12+.
- **Linux DEB Installer & Portable Tarball (`SpeakSync-vX.Y.Z-linux-installer.deb` / `-linux-portable.tar.gz`)**: Standalone packages for modern Linux distributions.

### Note for macOS Users (Ad-Hoc Signing & Accessibility Permissions)

macOS builds are currently ad-hoc signed while we work toward obtaining an Apple Developer certificate. Because macOS ties Accessibility permissions to an app's code signature, updating SpeakSync to a new release causes macOS to treat the new version as a separate app and drop the previous Accessibility grant. After installing an update, open **System Settings > Privacy & Security > Accessibility**, remove the previous SpeakSync entry, and re-enable the updated app (or select **Grant Accessibility Access...** from the top of the SpeakSync status bar menu to jump straight to that pane). We apologize for the inconvenience. Unfortunately, this app on it's own is not enough to incentivize an Apple Developer Account Purchase for someone one a student budget. The hope is to remedy that in the coming year by releasing apps that would both justify a monetary compensation and allow investment in such things.

---

## Building from Source

SpeakSync includes automated packaging scripts and a continuous integration matrix pipeline. For detailed platform-specific prerequisites and build commands for Windows, macOS, and Linux, refer to the [Building Guide](docs/BUILDING.md).

Quick start on Windows:

```powershell
# Create virtual environment and install dependencies
uv venv
uv pip install --python .venv\Scripts\python.exe -e ".[test]"
uv pip install --python .venv\Scripts\python.exe pyinstaller

# Run tests
.venv\Scripts\pytest.exe

# Build portable zip and setup installer
.venv\Scripts\python.exe scripts\build_windows.py
```

---

## Contributing & Feedback

If SpeakSync has been useful in your workflow, consider starring the repository on GitHub so other screen-reader and keyboard users can find it. If you're in a position to support ongoing development, [GitHub Sponsors](https://github.com/sponsors/Aarushb) helps fund the time and multi-OS/screen-reader testing needed to keep this tool maintained and free. Bug reports, cloud client tooltip samples, and feature requests are always welcome in [GitHub Issues](https://github.com/Aarushb/speak-sync/issues), and pull requests are gladly accepted.

[![Sponsor on GitHub Sponsors](https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-5540d6?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/Aarushb)

---

## License

Released under the [Mozilla Public License 2.0](LICENSE). Versions published before the change to MPL-2.0 were released under the MIT License, and those copies stay under it.

