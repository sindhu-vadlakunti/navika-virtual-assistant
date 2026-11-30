# NAVIKA Quest Gateway platform-tools bundle

Place the pinned, offline Android Platform Tools files in this folder before
shipping NAVIKA. At minimum this folder must contain:

- `adb.exe`
- `AdbWinApi.dll`
- `AdbWinUsbApi.dll`

These files must be copied from the approved Android Platform Tools release
used for the NAVIKA deployment image. The gateway always prefers this private
bundle and does not require Meta Quest Developer Hub, SideQuest or a global
`adb` installation in production.

During development only, `NAVIKA_ADB_PATH` or an already installed Developer
Hub/Android SDK `adb.exe` can be used. The Screen Cast status will label that
as a development fallback so it cannot be mistaken for the packaged runtime.
