# Image Tooling Adoption

## Adopted capability

- `ImageHash` (`ImageHash>=4.3.2`, already present in the AutonomousPipeline dependency set) is used for bounded perceptual-hash grouping of near-duplicate candidate images. The integration is metadata-only: it annotates groups for review and never deletes, merges, renames, or hides files.
- Upstream: https://github.com/JohannesBuchner/imagehash
- Upstream license: BSD 2-Clause; retain the upstream copyright/license notice if redistributing the library or its source. No upstream source files were copied into this project.

## Reference-only review

- `BatteryBrain/blender-asset-atlas` was reviewed for read-only discovery, deterministic asset identity, individual preview evidence, and explicit reconciliation failures. Its README explicitly states that no software license is included, so no code was copied or vendored. Its architecture is treated only as a design reference.
- Upstream: https://github.com/BatteryBrain/blender-asset-atlas

## Safety boundaries

- Similarity groups are suggestions, not duplicate truth. Distinct animation frames, color variants, LODs, and texture maps must remain separate.
- The current scan is bounded to 32 pHash candidates per folder request.
- Source files and `knowledge.db` are not modified by discovery or similarity grouping.
