# NAVIKA Cast (Android / Horizon OS)

A small Android app that captures the Quest's composited view (passthrough + the NAVIKA Unity MR app + UI) with the **MediaProjection** API and hardware H.264. The Unity project is not modified.

| Flavor | Package | Purpose |
|---|---|---|
| `probe` | `com.navika.cast.probe` | Gate G1 measurement: what MediaProjection really delivers. Debug-signed and never deployed |
| `cast` | `com.navika.cast` | Production headless cast service (added after G1) |

Code layout:
- `app/src/main/`: shared code, `capture/ProjectionSession` and `encode/H264Encoder`. The probe exercises the same classes the production app uses.
- `app/src/probe/`: the consent activity and the measurement service.

## Build (offline)

```powershell
powershell -ExecutionPolicy Bypass -File navika-cast-android\build.ps1 -Flavor probe [-Install]
```

The script uses the JDK, Android SDK and Gradle bundled with a Unity editor that has Android Build Support. It picks the newest editor under `Program Files\Unity\Hub\Editor`, unless `NAVIKA_UNITY_ANDROID` points at a specific `...\PlaybackEngines\AndroidPlayer` folder. Output goes to `Tools/quest-cast/` as `<name>.apk` plus `<name>.json` (package, version_code, sha256, protocol).

## Run the G1 probe

See [docs/QUEST_CASTING_AUDIT.md §6](../docs/QUEST_CASTING_AUDIT.md). In short: start the NAVIKA Unity app on the Quest, then run

```powershell
.venv\Scripts\python scripts\quest_cast_probe.py --label quest3
```

and approve **Entire view** in the headset. Evidence goes to `probe-results/`. That folder is gitignored because it contains imagery of the real room and people.
