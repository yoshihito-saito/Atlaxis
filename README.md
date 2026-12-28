# Atlaxis

Plan probe placement in a 3D rat or mouse brain atlas, select Neuropixels recording channels, and export the plan for acquisition.

## Install

- **Windows x64** — Run `Atlaxis-Windows-x64-Setup.exe` from the [latest release](https://github.com/yoshihito-saito/Atlaxis/releases/latest).
- **macOS Apple Silicon** — Open the [release DMG](https://github.com/yoshihito-saito/Atlaxis/releases/latest) and drag **Atlaxis.app** into **Applications**. If macOS blocks the unsigned app, verify the download source, then use **System Settings → Privacy & Security → Open Anyway**.
- **First launch** — Choose a data folder (default `Documents/Atlaxis`) for atlases, probes and plans. The installers include Python.
- **Updates** — Quit Atlaxis and run the new Windows installer or replace the Mac app. Your data folder and settings are retained.

## Plan a probe placement

1. **Load atlas** — Choose a rat or mouse atlas and check the Bregma origin. Atlaxis prefers a local copy and downloads missing supported atlases from [BrainGlobe](https://github.com/brainglobe/brainglobe-atlasapi). Saved plans retain their atlas version and calibration.
2. **+ Probe** — Choose a probe or import a custom JSON or CellExplorer MAT file. Verify the channel map against your probe, headstage, adapter and acquisition setup before recording. [Probe library and wiring](probes/README.md)
3. **Position the probe** — Set position, tilt and insertion depth. Open **Microdrive / holder…**, select a drive or an NP2 fixed holder (resin or metal), then click **Attach to probe**. Fixed holders follow the NP2 probe pose.
4. **Save & Update** — Save the plan and its exports. Reopen `atlaxis/plan.json` to edit, or use **Save As Different Plan** to keep a separate copy.

![Probe placement in CA1](docs/images/ca1-overview.jpg)

- **Headcaps** — Open **Settings → Implant hardware…** to add or edit a headcap. Change its position (mm) or rotation (degrees) to preview it in 3D. Uncheck its name to hide it and keep its placement. **OK** keeps the edits and **Cancel** restores the previous view.
- **Skull and craniotomy** — Enable **Skull (CT ref.)** to show the reference skull. Use **Make craniotomy** to draw openings. ML is left-positive in this editor. The skull gives an approximate fit.
- **Older plans** — If a legacy atlas is missing, restore its original data folder. To apply the current alignment preset deliberately, choose **Settings → Use atlas alignment preset**, then **Save & Update**.

## Select Neuropixels channels

1. Open **Select…**, draw a region of interest (ROI), choose **Region** and **Density**, then **Register**.
2. Click **Activate Channels** to select sites with [NeuroCarto](https://neurocarto.readthedocs.io/en/latest/). Activate priority regions first. In **Geometry**, double-click sites to toggle them. Magenta means active, green means available, and gray means blocked by an active site sharing the same channel.
3. Choose **Export → IMRO + selection**. Load the `.imro` file in [Open Ephys](https://open-ephys.github.io/gui-docs/User-Manual/Plugins/Neuropixels-PXI.html#imro-files) or [SpikeGLX](https://billkarsh.github.io/SpikeGLX/help/imroTables/).

![Selected channels in dorsal and ventral CA1](docs/images/ca1-rois.jpg)

## Exported files

- **Plan folder** — `<plan-folder>.xml`, `chanMap.mat` and `anatomical_map.csv` combine probes in plan order. If wiring is unknown, you can still save the plan, but Atlaxis skips the MAT export. Add recording metadata to the XML before use.
- **Coordinates** — `physical_xyz_um` stores 3D positions in µm (AP, right-positive ML, DV). Distances between probes in the flattened channel map are approximate.
- **Neuropixels routing** — IMRO fills all 384 channels. Extra sites may fall outside your ROI. The companion `.active_channels.csv` marks targets with `is_target=1`, and `.selection.json` restores the selection. Both are under `atlaxis/`.

[Data-folder guide](src/probe_planner/data/README.md) · [Build from source](docs/development.md) · [GPL v3.0 license](LICENSE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
