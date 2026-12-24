<p align="center">
  <img src="assets/icons/PourTask-256.png" width="96" alt="PourTask icon">
</p>

<h1 align="center">PourTask</h1>

<p align="center">
  A calm, local-first task manager made for the Windows desktop.
</p>

<p align="center">
  <a href="https://github.com/pour-soi/PourTask/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/pour-soi/PourTask?label=release&color=5B82F7"></a>
  <img alt="Windows" src="https://img.shields.io/badge/platform-Windows-5B82F7">
  <img alt="Local-first" src="https://img.shields.io/badge/data-local--first-5B82F7">
  <a href="https://github.com/pour-soi/PourTask/actions/workflows/build.yml"><img alt="Windows build" src="https://github.com/pour-soi/PourTask/actions/workflows/build.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-5B82F7"></a>
</p>

<p align="center">
  <a href="https://github.com/pour-soi/PourTask/releases/latest"><strong>Download for Windows</strong></a>
  ·
  <a href="README_CN.md">简体中文</a>
</p>

![The Tasks list with Enroll and Exit columns](docs/images/pourtask-main.png)

PourTask keeps a local list of people moving through two steps, **Enroll** and **Exit**. Add a name today and finish the second step next month. Each check records its own date. If you use PourAgenda, you can see upcoming appointments alongside your list.

## Download v2.0.0

| Windows download | How to use it |
| --- | --- |
| [Windows Setup](https://github.com/pour-soi/PourTask/releases/download/v2.0.0/PourTask-v2.0.0-Windows-Setup.exe) | Run the installer to add PourTask to your Start menu. |
| [Portable ZIP](https://github.com/pour-soi/PourTask/releases/download/v2.0.0/PourTask-v2.0.0-Windows.zip) | Extract the archive and keep `PourTask.exe` beside its `_internal` folder. |

See the [release notes and checksums](https://github.com/pour-soi/PourTask/releases/tag/v2.0.0). Windows may show an unknown-publisher warning for unsigned builds.

**Upgrading from v1?** Open the old version and choose **Settings → Local Data → Export Backup** before starting v2. Keep that backup separately. The new version upgrades your local database, and v1 cannot open the upgraded database. Your original tasks and completion history remain under **Settings → Local Data → Previous tasks**.

## Track a name from Enroll to Exit

1. In **Tasks**, type a name and press **Enter**. People with the same name have separate records. Click a name to rename or delete that entry.
2. Check **Enroll** when the first step is done. People still waiting to enroll stay at the top. Within each group, the list follows the order you added people.
3. Check **Exit** to move the entry to **Completed**. To correct a mistake, expand **Completed** in the main window and clear **Exit**.

## Desktop widget

<p align="center">
  <img src="docs/images/pourtask-widget.png" width="390" alt="Desktop widget with active names above upcoming appointments">
</p>

Turn on **Settings → Desktop Widget**. Check off either step directly on the desktop. The top section shows active names and the bottom section shows appointments. Each shows up to five entries at a time and scrolls independently.

## Appointments from PourAgenda

![Upcoming appointments in PourTask](docs/images/pourtask-appointments.png)

In **Settings → PourAgenda Sync**, paste a personal read-only token issued by PourAgenda. **Test connection** checks access without saving the token or importing appointments. Choose **Connect** to start syncing. Keep the same PourAgenda account for each local database, including when replacing a token.

With automatic sync enabled, PourTask refreshes on startup and every five minutes while running. **Appointments** lists ongoing and upcoming events in time order. Hover over a title to see its time. The current feed omits private notes. Changes to your names and checkmarks stay on this PC.

You can work offline with your local list and the last successful import. **Disconnect** removes the saved token and keeps local data. See the [setup and data guide in Chinese](docs/POURAGENDA-SYNC.md).

## Local data and privacy

Both editions use the current Windows user's `%LOCALAPPDATA%\PourTask` folder. You can manage names without an account or a network connection. No telemetry or automatic log uploads are included.

Backups can contain names and appointment details. Store them privately. Windows protects the optional read token separately from the database and its backups.

## Technology

PourTask is built with [Python](https://www.python.org/), [PySide6](https://doc.qt.io/qtforpython-6/), Qt Quick/QML, and SQLite. Windows releases are packaged with PyInstaller and Inno Setup.

<details>
<summary>Run from source</summary>

Python 3.12 or newer is required.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\scripts\run_dev.ps1
```

Run the test suite

```powershell
.\scripts\test.ps1
```

</details>

## License

PourTask is available under the [MIT License](LICENSE).
