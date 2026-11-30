# NAVIKA Visual Guidance app (Quest)

Put the Unity build of the NAVIKA Visual Guidance app (`.apk`) in this folder. The Platform Admin installs or upgrades it on the USB-connected Quest from **Super Admin > Ship and Storage > Quest Visual Guidance app**. APK files here are stored with Git LFS (see `.gitattributes`); run `git lfs install` once on a new PC before cloning or pulling.

- Only the package `com.EdgeforceSolutionPvtLtd.Navika` is accepted. Set `NAVIKA_VISUAL_GUIDE_PACKAGE` to change it.
- Versions come from the APK itself. Before each release, raise **Version** (shown as the version name) and **Bundle Version Code** (the build number Android compares) in Unity Player Settings. A rebuild that keeps the same Bundle Version Code is still detected through its SHA-256, but it shows as "different build" instead of an upgrade.
- If the folder holds several APKs, the one with the highest Bundle Version Code is used.
