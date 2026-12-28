# Implant hardware in the planning scene

Load the specified NP2 fixed holders and headcaps as independently positioned
planning models alongside the atlas, skull and probes.

1. Export assembled housing surfaces in millimeters from the supplied designs,
   preserving the material-specific bases and excluding reference electronics.
2. Add a hardware chooser with rigid placement relative to Bregma.
3. Persist the selected models and placements with plans and undo history.
4. Bundle the surfaces in desktop distributions and check the loading path.

## Result

- NP2 holders use the SQ075 holder and the corresponding resin or metal base
  STL from concept_21_WRPHD_square_pin, in their original assembly coordinates.
- Mouse models use v14 Fold_Record and Pin_Record STEP assemblies. Both include
  the closed upright housing and recording lid. The hinged version includes
  its four pins. Reference probes, electronics and fit samples were excluded.
- The open-top rat model uses all five upright ver2_2 production STLs.
- Meshes are stored in mm around the bounding footprint center at minimum CAD Z.
  CAD (Y, X, -Z) maps to (AP, right-positive ML, ventral-positive DV).
  Placement is manual and independent of probe motion. Hardware plans use
  schema 6; plans without hardware continue to save as schema 5.
- Reviewed the scoped diff and exercised the Qt chooser's Add button for each
  of the five models in one offscreen scene check. All five actors contained
  polygon data. Plan round-trip, physical fit and desktop builds were not tested.

## Local Windows update

1. Identify the hardware build as 0.3.4 and freeze the current sources and assets.
2. Package with the per-user installer and update this PC's existing installation.
3. Verify installed files and exercise hardware loading in the installed app.

Publish the same source on main and tag v0.3.4. Build the Windows x64 and
macOS arm64 release assets from the tag and verify the matching source archive.

## Probe attachment revision

The user requested that the NP holders share the microdrive selector. Supersede
the tagged 0.3.4 build before publishing a release.

1. Attach either fixed holder to the selected NP2 probe with the existing
   mount lifecycle and the CAD package datum; retain independent headcaps.
2. Persist probe ownership and preserve the positions of older free-standing holders.
3. Check the selector/attachment path, rebuild and install 0.3.5, and publish its tagged build.

One offscreen source check used the catalog single-shank NP2 probe, selected
each fixed holder in the microdrive dialog, attached it, and rendered its CAD
surface in the probe scene. Both passed. The headcap menu retains the three
headcaps. Schema 7 records fixed holders on their probe instances.

The intermediate local 0.3.4 installation and its five mesh hashes were
verified. The 0.3.5 Windows installer was built, but installation was
deferred because the running 0.3.4 window contains unsaved changes.
Both jobs in [build 51130663468](https://github.com/yoshihito-saito/Atlaxis/actions/runs/51130663468)
succeeded for commit `47e29a0`. The two installers and matching source ZIP
were verified and [v0.3.5](https://github.com/yoshihito-saito/Atlaxis/releases/tag/v0.3.5)
was published as Latest. Packaged 0.3.5 GUI operation remains unverified.

## Edit placed hardware

1. Preview pose edits and per-model visibility changes in the existing hardware dialog.
2. Commit edits together on OK, restore on Cancel, and save hidden placements.
3. Check the edit, hide and restore path with two instances of the same headcap.

The existing pose table now previews edits and checkbox changes independently
for each row. Only plans with hidden hardware need schema 8. One offscreen
Qt/VTK check edited and hid the second of two identical headcaps, saved and
reopened the plan, and showed it again at its edited pose. It also loaded
all-visible placements without a visibility field. Reviewed the scoped diff.
After the user closed Atlaxis, the Windows installer in `dist/release-v0.3.6/`
upgraded this PC from 0.3.4 to 0.3.6 (exit 0). Verified the installed version,
executable and five hardware mesh hashes, and the configured data folder.

## Local v15 headcaps

Goal: add v15 folding and pin-hinge mouse headcaps to the installed chooser while preserving all existing choices, stored poses and plans.

1. Generate two closed recording assemblies in mm, retaining the v14 registration origin for direct comparison.
2. Add separate model IDs and VTP assets to the existing hardware catalog. Keep existing IDs and plan schemas unchanged.
3. Exercise the new choices and stage a local Windows application build.
4. Update this PC through the per-user installer, leaving saved data intact. No release or push.

Added two distinct v15 assets and chooser entries. The closed assemblies use the
recording cover and the v14 coordinate frame. Existing model IDs and pose handling
are unchanged. The offscreen Qt chooser added both models and loaded the folding
mesh (17,762 points and 35,536 cells) and the pin hinge mesh (19,607 points and
39,242 cells). Both original mouse choices remain available.

Built the local 0.3.6 package under dist/local-v15 to keep the release artifacts
separate and shorten build paths. After the user saved and closed Atlaxis, the
per-user installer exited with code 0. The installed executable matched the
staged build and all seven installed VTP hashes matched the source assets.

No saved plans were edited. No live GUI round trip with a saved plan, physical fit
test or broad test suite was run. A plan using the new IDs needs a build with the
v15 catalog and meshes.

## Publish 0.3.6

1. Include live hardware editing, per-placement visibility and both v15 meshes
   in the release commit. All seven source meshes matched the local installation.
2. Push main and the annotated tag, then run the desktop workflow on the tag.
3. Verify the downloaded artifacts and tagged sources before publishing Latest.

Pushed commit `03b8b8f` and annotated tag `v0.3.6`. Both jobs in
[desktop build 52344234395](https://github.com/yoshihito-saito/Atlaxis/actions/runs/52344234395)
succeeded. Source versions and tag commit matched. The Windows source archive
used CRLF for the two v15 VTP XML files; normalizing line endings reproduced
the tagged blobs exactly. Verified both artifact digests and all three uploaded
asset sizes and SHA-256 hashes. GitHub confirmed
[v0.3.6](https://github.com/yoshihito-saito/Atlaxis/releases/tag/v0.3.6) as Latest.
