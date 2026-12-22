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
