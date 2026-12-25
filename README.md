# Pomme Offline

<p align="center">
  <a href="https://github.com/muzammilshafique/pomme-offline/actions/workflows/release.yml"><img src="https://github.com/muzammilshafique/pomme-offline/actions/workflows/release.yml/badge.svg" alt="Downstream Release"></a>
  <a href="https://github.com/muzammilshafique/pomme-offline/releases/latest"><img src="https://img.shields.io/github/v/release/muzammilshafique/pomme-offline?label=latest%20release" alt="Latest Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0%20%2F%20AGPL--3.0-blue" alt="GPL-3.0 / AGPL-3.0"></a>
</p>

An automated downstream build of [**Pomme**](https://github.com/PommeMC/Client) — a high-performance Minecraft: Java Edition client written from scratch in **Rust** and **Vulkan** (supporting servers from **1.20 through 26.3** and embedded singleplayer via [**SteelMC**](https://github.com/Steel-Foundation/SteelMC)) — configured to allow **local/offline usernames, singleplayer, and offline-mode multiplayer without mandatory Microsoft sign-in**, while preserving full Microsoft authentication for online-mode servers.

> **Upstream attribution:** All core rendering, protocol translation, physics, UI, and singleplayer engineering are the work of [PommeMC/Client](https://github.com/PommeMC/Client) and [Steel-Foundation/SteelMC](https://github.com/Steel-Foundation/SteelMC). This repository maintains a minimal automated downstream patch ([`downstream/apply.py`](downstream/apply.py)) and release pipeline. No proprietary Minecraft code or game assets are bundled.

---

## Key Downstream Differences

1. **No Mandatory Microsoft Login Gate**: Reuses Pomme's existing offline development launch support inside full `--release` optimized native Rust/Vulkan builds (`mimalloc`, precompiled SPIR-V shaders, no debug validation layers).
2. **In-Menu & CLI Local Usernames**:
   - **In-Menu**: Click the **Account** (person) icon on the title screen, enter any 1–16 character username, and press **Enter** or click **Set Username**. Your offline username is persisted in `options.json` and uses vanilla `OfflinePlayer:<username>` UUIDs.
   - **CLI**: Launch with `--username <Name>` (and optionally `--uuid <UUID>`) to override the session username from the terminal.
3. **Singleplayer & Offline-Mode Multiplayer**: Create and play singleplayer worlds (powered by embedded SteelMC) or connect to `online-mode=false` LAN/multiplayer servers immediately.
4. **Online-Mode Multiplayer Preserved**: Click **Account → Sign In** at any time to authenticate with a Microsoft account that owns Minecraft: Java Edition and join `online-mode=true` servers with Mojang session auth, profile keys, and skins.
5. **Upstream Update Isolation**: Disables automatic self-overwriting from `PommeMC/Client` releases and uses a distinct Windows Inno Setup `AppId` and install directory (`%LOCALAPPDATA%\Programs\PommeOffline`) so upstream updates or installers never overwrite this client.
6. **Automated 30-Minute Upstream Release Sync**: [`.github/workflows/release.yml`](.github/workflows/release.yml) polls `PommeMC/Client` every 30 minutes for new published stable `client-v*` releases, fetches the exact tagged upstream source and submodules, applies [`downstream/apply.py`](downstream/apply.py), runs automated unit/integration tests, and atomically publishes verified releases.

---

## Installation

Download the latest verified builds from [**Releases**](https://github.com/muzammilshafique/pomme-offline/releases/latest):

| Platform | Artifact | Format |
| --- | --- | --- |
| **Linux x86-64** | `pomme-offline-linux-x86_64.AppImage` | Self-contained AppImage (static type2 runtime; no `libfuse2` required) |
| **Linux x86-64** | `pomme-offline-linux-x86_64.tar.gz` | Portable tarball (`pomme-client`, `.desktop`, icon, licenses) |
| **Windows x64** | `pomme-offline-windows-x64-setup.exe` | Per-user Inno Setup installer |
| **Windows x64** | `pomme-offline-windows-x64.zip` | Portable ZIP archive |
| **Source** | `pomme-offline-<version>-source.tar.gz` | Complete corresponding patched source (including `SteelMC` submodule) |

### Arch Linux

Ensure you have working Vulkan drivers installed for your GPU (plus `alsa-lib` for audio):

```bash
# Pick the Vulkan ICD matching your GPU:
#   AMD:    sudo pacman -S vulkan-icd-loader vulkan-radeon alsa-lib
#   Intel:  sudo pacman -S vulkan-icd-loader vulkan-intel alsa-lib
#   NVIDIA: sudo pacman -S vulkan-icd-loader nvidia-utils alsa-lib
```

#### Option A: AppImage (Recommended)

```bash
curl -fLO https://github.com/muzammilshafique/pomme-offline/releases/latest/download/pomme-offline-linux-x86_64.AppImage
curl -fLO https://github.com/muzammilshafique/pomme-offline/releases/latest/download/SHA256SUMS.txt
sha256sum --ignore-missing -c SHA256SUMS.txt

chmod +x pomme-offline-linux-x86_64.AppImage
./pomme-offline-linux-x86_64.AppImage
```

#### Option B: Portable `.tar.gz`

```bash
curl -fLO https://github.com/muzammilshafique/pomme-offline/releases/latest/download/pomme-offline-linux-x86_64.tar.gz
curl -fLO https://github.com/muzammilshafique/pomme-offline/releases/latest/download/SHA256SUMS.txt
sha256sum --ignore-missing -c SHA256SUMS.txt

tar -xzf pomme-offline-linux-x86_64.tar.gz
./pomme-offline-*-linux-x86_64/pomme-client
```

### Windows x64

1. Download `pomme-offline-windows-x64-setup.exe` (installer) or `pomme-offline-windows-x64.zip` (portable) and `SHA256SUMS.txt` from [Releases](https://github.com/muzammilshafique/pomme-offline/releases/latest).
2. Optional PowerShell checksum verification:
   ```powershell
   (Get-FileHash .\pomme-offline-windows-x64-setup.exe -Algorithm SHA256).Hash.ToLower()
   Get-Content .\SHA256SUMS.txt
   ```
3. Launch the installer or `pomme-client.exe` (builds are unsigned; if Windows SmartScreen prompts on first launch, choose **More info → Run anyway**).

---

## Usage & Game Assets

- **First Launch (Assets)**: Pomme Offline ships **zero proprietary Minecraft assets**. On first launch, it automatically downloads the required vanilla asset objects from Mojang's CDN into `~/.local/share/pomme` (Linux) or `%LOCALAPPDATA%\Pomme` (Windows), or you can point `--assets-dir` and `--versions-dir` at an existing installation (see [`BUILDING.md`](BUILDING.md)).
- **Changing Offline Username**:
  - From the title screen, click the **Account** icon, type your desired username, and click **Set Username** (or press **Enter**).
  - Or launch from the command line:
    ```bash
    ./pomme-offline-linux-x86_64.AppImage --username YourName
    ```
- **Joining Online-Mode Servers**:
  - Click the **Account** icon → **Sign In** to authenticate via your browser with a Microsoft account that owns Minecraft: Java Edition. Click **Sign Out** at any time to return to offline mode.

---

## Building From Source

Clone with submodules (required for `third_party/SteelMC`):

```bash
git clone --recurse-submodules https://github.com/muzammilshafique/pomme-offline.git
cd pomme-offline

# Re-verify downstream patches (idempotent)
python3 downstream/apply.py .

# Stage OpenAL Soft native library and build optimized release binary
python3 tools/fetch_openal.py openal --require
POMME_EMBED_OPENAL="$PWD/openal" cargo build -p pomme-client --release
```

Requires the Rust nightly toolchain pinned in [`rust-toolchain.toml`](rust-toolchain.toml), the Vulkan SDK (`shaderc`), `cmake`, and on Linux `libvulkan`, `libxkbcommon`, `wayland`, `alsa-lib`, `systemd-libs` (`libudev`), and `dbus`. See [`BUILDING.md`](BUILDING.md) for detailed platform prerequisites.

---

## License & Attribution

- **Pomme Client**: Licensed under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)** — see [`LICENSE`](LICENSE). Upstream project: <https://github.com/PommeMC/Client>.
- **Integrated Singleplayer (`pomme-singleplayer` / `SteelMC`)**: Licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)** — see [`LICENSE-AGPL-3.0`](LICENSE-AGPL-3.0) and `third_party/SteelMC/LICENSE`, combined with the GPL-3.0-or-later client pursuant to GPLv3 Section 13. Upstream project: <https://github.com/Steel-Foundation/SteelMC>.
- **Third-Party Notices**: See [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md) for downstream modification notices (GPLv3 §5 / AGPLv3 §5) and embedded/third-party component licenses (including OpenAL Soft under LGPLv2).
- **Disclaimer**: Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft. Not an official PommeMC release; please do not report downstream offline-patch issues to the upstream PommeMC issue tracker.
