# First-launch atlas discovery and download

## Goal and scope

Make supported atlas candidates available on a fresh installation and use the
official BrainGlobe 3/S3 distribution for new downloads. Preserve existing v2
data and saved-plan versions, coordinate conventions, physical units, and label
IDs. Build v0.3.1 with the existing desktop workflow, update this PC's Windows
installation, and publish matching Windows/macOS installers and source as Latest.
The initial v0.3.0 build stopped before packaging; deliver the repaired build as
v0.3.1 without replacing the existing v0.3.0 tag.

## Implementation steps

1. Trace the GIN failure and inspect the official S3 reader/data contracts.
2. Update the runtime/dependency and integrate S3 images and meshes, preserving
   bounded image-memory use and a separate reader for existing v2 folders.
3. Make chooser versions explicit and retain coordinate/preset contracts for
   recognized grids; check one fresh Allen mouse loading path.
4. Synchronize package/runtime/lock versions to 0.3.1, commit and tag the release,
   push it, and run the existing native desktop workflow.
5. Verify matching artifacts, install the Windows update, publish the release,
   and record the final outcome and validation limits.

## Findings

- The GIN home page responds, but the catalogue request took approximately
  42 seconds; the original chooser aborted requests after 10 seconds.
- The archive began responding after approximately 64 seconds. Its first 1 MiB
  was valid gzip data, confirming that the archive endpoint was reachable from
  this connection after a slow initial response.
- BrainGlobe 2.3.1 makes repeated catalogue requests and downloads archives without
  request timeouts. BrainGlobe v3's S3 content uses a different data format.
- The earlier candidate-display fix is an existing task-owned change and is kept.

## Decisions and changes

- Initialize the chooser from its existing five supported atlas/version pairs;
  cached, online, and installed versions still override those initial entries.
- Increase the asynchronous catalogue request's inactivity timeout from 10 to
  90 seconds and explain the slow response while candidates remain selectable.
- The initial v0.2.3 fix kept the upstream downloader after one successful first
  download. A subsequent user screenshot exposed an additional preflight failure;
  the follow-up below corrects the archive transport while retaining v2 data.

## Validation and remaining work

- Reviewed the scoped source diff.
- Ran one first-download check through `prepare_storage`, `activate_storage`, and
  `load_atlas` with an isolated temporary data folder containing zero atlas files.
  Downloaded `allen_mouse_50um` v1.2 (approximately 66 MB) and opened annotation
  and reference images, both shape `(264, 160, 228)` at 50 um resolution. The root
  mesh file existed. The operation completed in 362.05 seconds, and temporary
  data were removed after closing the memory maps.
- No package-wide tests or GUI checks were run. Other atlas archives were not
  downloaded in full.

## Desktop release

- The user authorized rebuilding, local installation, and release publication.
- Build commit `9b6c8685cad3a9682f45cc82e60ba47a3326c83b` and annotated tag
  `v0.2.3` were pushed. The
  [desktop build](https://github.com/yoshihito-saito/Atlaxis/actions/runs/39480847095)
  succeeded for Windows x64 and macOS arm64.
- Both downloaded Actions archives matched their API sizes/SHA-256 digests.
  Their source ZIPs matched the tagged commit and package/runtime/lock version
  0.2.3.
- After a normal close request, the user saved and closed the running application.
  The Windows installer exited 0 and the uninstall registry confirmed version
  0.2.3 at `C:\Users\aalab\AppData\Local\Programs\Atlaxis`.
  The installation log is `dist/release-v0.2.3/install-windows.log`.
- The installed Windows installer SHA-256 is
  `206477364f6e8dd84ebf74995717dfda13d0fb9432b12ccdde6ba1cf3fd6e0e8`.
- [Atlaxis v0.2.3](https://github.com/yoshihito-saito/Atlaxis/releases/tag/v0.2.3)
  is published as Latest with the Windows installer, macOS DMG, and matching
  source ZIP. All uploaded sizes/SHA-256 digests matched the prepared files;
  the public Windows installer is the one used for the local update.
- Packaged GUI operations and atlas downloads were not tested. The source-based
  first-download result above is unchanged; native build and artifact checks do
  not establish full GUI or scientific validation.

## v0.2.4 follow-up: archive preflight failure

The user reported `GIN server is down.` when loading Allen mouse after installing
v0.2.3. The upstream downloader probes the GIN home page with a five-second
timeout before fetching the archive. This check is independent of the chooser's
90-second timeout and can block access to an otherwise reachable archive.

Implementation steps:

1. Compare the home-page probe and archive request using the packaged SSL files.
2. Pass the chooser's selected atlas version to the loader and replace the
   upstream preflight/download path with bounded direct resource requests.
3. Download into temporary staging, then publish a fully extracted atlas; retain
   BrainGlobe's existing local-data loading and version checks.
4. Check one fresh Allen mouse download, rebuild v0.2.4, install it, and publish
   matching native installers/source with the existing release workflow.

A direct v2 transport with selected-version forwarding, staged extraction, and
bounded connection retries was implemented but not released. The installed app
and published release remained v0.2.3 at that stage; v0.2.4 was not published.

Follow-up evidence:

- A process using the installed `_ssl.pyd` and bundled CA file reproduced a
  five-second connection timeout to the GIN home page and a ten-second connection
  timeout to the Allen mouse archive.
- The one isolated first-download check with the new transport also failed:
  all three 30-second connection attempts timed out. No atlas was published to
  the temporary data folder; the temporary folder was removed on failure.
- A normal Python/SSL environment likewise timed out connecting to the GIN home
  page and catalogue. Increasing request timeouts alone has not restored access.
- Official S3 manifests for `allen_mouse_50um` versions 3.0 and 3.1 are reachable.
  They describe shape `(264, 160, 228)`, 50 um resolution, and ASR orientation,
  but have independently versioned components. This does not establish data
  equivalence with the v1.2 archive.
- The user explicitly selected migration to BrainGlobe 3/S3 while retaining
  existing atlas data and saved plans. The unsuccessful v0.2.4 approach is
  superseded; its failed connection result is retained above.

## v0.3.0 migration decisions

- Use the official pinned BrainGlobe 3.0.3 reader and its required Python 3.12
  runtime. Existing Neuropixels code requires Python >=3.11 and permits 3.12.
- New atlas data remain versioned separately from v2 folders and saved plans.
  Existing local v2 TIFF/JSON/OBJ data remain readable; a plan requiring an
  unavailable legacy version must request that original data rather than load
  a different version silently.
- Materialize S3 images into an exact, unresampled disk-backed cache in bounded
  slabs. Convert official decoded mesh objects into local OBJ files in the
  reader's ASR/micrometre coordinates; retain the existing rendering pipeline.
- Respect the selected NGFF level's physical translation: express both decoded
  meshes and the existing physical Bregma landmark relative to the first voxel.
  Allen 50 um v3.1 records a 20 um origin on each axis in both image components.
  Image values, label IDs, resolution, pitch and in-vivo scale are unchanged.
- Fetch the selected image level completely before publishing its TIFF cache;
  an interrupted Zarr download must not be treated as complete merely because
  its chunk directory exists. Cache publication uses a temporary file and rename.
- Keep first-launch candidates and show version explicitly. Online discovery
  uses the S3 catalogue and recognized preset versions only.
- Bundle Wasmtime's platform library at its package-relative location, as its
  ctypes loader constructs that location dynamically in the new dependency.

## BrainGlobe 3 migration validation and release progress

- Reviewed the scoped source diff. Ran the existing `AtlasLoader.run` path once
  with an empty, isolated temporary data folder and Allen mouse 50 um v3.1.
  Official S3 metadata/images/meshes and the mouse CT reference downloaded;
  the annotation and reference opened as disk-backed arrays of shape
  `(264, 160, 228)`, `uint32`/`uint16`, 50 um spacing, ASR orientation.
- The loading path prepared 683 region meshes and a 50,000-cell display outline,
  and reached its loaded signal with the skull available in 350.25 seconds.
  Both NGFF image origins were `(20, 20, 20)` um and the resulting Allen Bregma
  was `(5380, -20, 5680)` um relative to the first voxel. The common origin shift
  cancels in displacement relative to Bregma; pitch and scale are unchanged.
- The process exited 0. Its temporary data folder was removed after exit;
  ignored `.tools/s3-first-load-result.json` and `.tools/s3-first-load.log` retain
  the local result. No tests were added or package-wide suites run.
- Other resolutions, rat volumes, existing legacy-folder runtime loading,
  packaged GUI operation, and anatomical landmark accuracy were not validated.
- The v0.3.0 build at `5ddfa43214a577c7558f439b7b309230c80432c6` failed
  on both platforms in the existing license collection step:
  `No license text found for itkwasm-downsample 2.0.2`. No installers were
  published or installed. The
  [failed build](https://github.com/yoshihito-saito/Atlaxis/actions/runs/39507807100)
  and tag are retained.
- Add the original Apache-2.0 license from ITK-Wasm commit
  `36cf6e457acd4ca24cde2a1ae95604f2698d1029`, whose downsample dispatcher and
  WASI version files both read 2.0.2. Pin the supplemental notices to those
  versions without weakening the missing-notice check. Publish as v0.3.1.
- Reran the failed runtime license-collection stage locally with the corrected
  notices: 88 distributions and Python notices collected successfully. The
  native build will additionally collect its build-tool notices. Atlas-loading
  logic was unchanged after the successful S3 check above.
- Build commit `a303fd1258d0292c0d52aac717a05f387b247a49` and annotated tag
  `v0.3.1` were pushed. The
  [native build](https://github.com/yoshihito-saito/Atlaxis/actions/runs/39508332187)
  succeeded for Windows x64 and macOS arm64, including build-tool notices.
- Both downloaded Actions archives matched their API sizes and SHA-256 digests.
  Their source ZIPs matched the tagged commit and package/runtime/lock version
  0.3.1. All three uploaded release assets matched the prepared sizes/digests.
- With Atlaxis closed, the verified Windows installer exited 0. The uninstall
  registry confirmed version 0.3.1 at
  `C:\Users\aalab\AppData\Local\Programs\Atlaxis`; the executable exists there.
  The installation log is `dist/release-v0.3.1/install-windows.log`.
- [Atlaxis v0.3.1](https://github.com/yoshihito-saito/Atlaxis/releases/tag/v0.3.1)
  is published as Latest with the Windows installer, macOS DMG and matching
  source ZIP. The public Windows installer is the one used for this PC's update.
- Asset SHA-256 values:
  - Windows: `20860d3984cbe59eb33300155c41509eb78e22335814536f26bba4f6bdbe4d51`.
  - macOS: `2bb6244602d256d703d419a32a93c0f4bac6d535324d52752218701d26c82c37`.
  - Source: `6fdd093878b7317f2f4dd4662ebb1a41099f64ec33e914867e27f283843549ea`.
- Delivery is complete. The source-run validation and its limits above remain
  unchanged: packaged GUI operation, other resolutions/rat data, legacy-folder
  runtime loading and anatomical landmark accuracy were not validated.

## 2026-10-24 Windows upgrade follow-up

Goal: fix the packaged startup error `Module use of python311.dll conflicts
with this version of Python` after updating from the Python 3.11 bundle to
v0.3.1's Python 3.12 bundle. Keep user atlases, plans, probes and settings.

Findings: the installed `_internal` contains both `python311.dll` and
`python312.dll`, and both cp311/cp312 VTK extensions. VTK's `find_lib_path`
glob selects the first matching native module without checking its Python ABI.
The Windows installer only overwrites incoming files and leaves obsolete names.

Implementation steps:

1. Make the Windows installer replace only its owned `{app}\_internal` runtime
   before copying the new bundle; retain all user-data locations.
2. Synchronize package/runtime/lock versions to 0.3.2, commit and tag the fix,
   and rebuild with the existing native desktop workflow.
3. Install over the currently mixed runtime and check the installed files and
   actual application startup. Keep this check scoped to the reported failure.
4. Publish the matching release artifacts and record the result and limits.

Outcome:

- Added `[InstallDelete]` for `{app}\_internal` before the installer copies the
  new bundle. No atlas-loading, coordinate or user-storage logic changed.
- Build commit `5a0726c1901f30aadf482430ce51c706916c65c4`, annotated tag `v0.3.2`,
  and [desktop build 40104690903](https://github.com/yoshihito-saito/Atlaxis/actions/runs/40104690903)
  completed successfully for Windows x64 and macOS arm64.
- Before installing, verified the replacement folder was the normal `_internal`
  subdirectory of the existing Atlaxis installation, the configured user-data
  folder was outside it, and Atlaxis was not running. The affected mixed runtime
  was retained until the new installer replaced it, so this exercised upgrading
  the installation that produced the reported error.
- The installer exited 0 and registered version 0.3.2. `python311.dll` was absent,
  the installed VTK directory contained zero cp311 modules, and the cp312 VTK
  core was present. The user-data root remained available. Installation log:
  `dist/release-v0.3.2/install-windows.log`.
- Launched the installed executable and visually confirmed the Atlaxis main
  window opened without the reported error using Windows Computer Use. Left
  the application open. This scoped check stopped at startup; no tests were
  added and no package-wide test suite or atlas download was run again.
- [v0.3.2](https://github.com/yoshihito-saito/Atlaxis/releases/tag/v0.3.2) is
  published as Latest. Both Actions archives matched their API sizes/digests;
  source commits and package/runtime/lock versions matched the tag. Uploaded
  asset sizes/digests matched the prepared files. The public Windows installer
  is the same one used for the verified local upgrade.
- Asset SHA-256 values:
  - Windows: `9850438ef873621b65d0bf4a1c9cbee35e4e7237bc8dc185911310ec3ea46fd9`.
  - macOS: `847af3c43624551ab677b88b9dbf9a02f8ad4fa16c3cf716992f9638d874bf4d`.
  - Source: `7f668483443e1fe8787d2eb6aaf96adaf0cca949eb78d5f18520c2f2d0a48f88`.
- This resolves the reported Windows startup failure. Full packaged atlas
  loading, macOS interactive operation and anatomical accuracy remain outside
  this follow-up's validation scope.

## 2026-12-08 BrainGlobe reader update

Goal: update only atlas acquisition and selection for BrainGlobe Atlas API
3.1.0. Keep versioned plans, calibrated grids and coordinate transforms intact.

1. Pin the published reader and its official BrainGlobe remote.
2. Prefer a locally prepared version when no exact version was requested.
3. Make the reader's download progress safe in a window without a console.
4. Review the integration diff and check the reported first-download path.

Outcome: only the BrainGlobe distribution changed in the lockfile. The chooser
and unversioned loader prefer a prepared local grid. Explicit versions and
saved-plan calibration still use the original paths. The desktop entry point
disables tqdm terminal progress when standard error is absent.

One scoped source-environment check used the official 3.1.0 wheel, an empty
temporary data directory, no stderr and the desktop progress setting. The
reader downloaded Waxholm v3.0 metadata from S3 and opened the 1024 x 512 x
512 ASR grid at 39 um on each axis (exit 0). This exercised metadata acquisition,
not volume or mesh loading. Reviewed the task diff. No installer build,
packaged GUI run, full-volume download or test suite was run.

### Local Windows update

1. Assign patch version 0.3.3 and build the locked Windows x64 bundle.
2. Package with the existing per-user installer and upgrade the installed app.
3. Check installed versions, launch the updated executable and exercise Load atlas.

Built with Python 3.12.12, PyInstaller 6.22.3 and portable Inno Setup 6.7.4.
The installer exited 0, registered Atlaxis 0.3.3 and installed BrainGlobe
3.1.0. The installed executable matched the build by SHA-256. The installed
GUI selected the local Waxholm rat v1.2 by default. After Load it displayed
“Loaded · 39 × 39 × 39 µm voxels”. Left the loaded window open.
Installer: `dist/release-v0.3.3/Atlaxis-Windows-x64-Setup.exe`. Local build
and install only. A full first download in the packaged GUI was not exercised.

### Publish v0.3.3

1. Push the reviewed changes and annotated v0.3.3 tag to origin/main and origin.
2. Build both desktop installers from the tag. Use the listed macOS 15 arm64
   runner because macOS 14 is no longer in the hosted runner inventory.
3. Verify the build artifacts and tagged source, then publish the three assets
   as the latest stable release.

Pushed release commit `57f32194f88df59b590048531efd2c1c0ff5ec52` to main
and tagged it v0.3.3. Both jobs in [desktop build 48114183940](https://github.com/yoshihito-saito/Atlaxis/actions/runs/48114183940)
succeeded. Both artifact digests and source ZIP commit/version metadata were
verified. The three uploaded assets matched the prepared sizes and SHA-256
digests. GitHub confirmed [v0.3.3](https://github.com/yoshihito-saito/Atlaxis/releases/tag/v0.3.3)
as Latest. The interactive Windows check above used the local build.
