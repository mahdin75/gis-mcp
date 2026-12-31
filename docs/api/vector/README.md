### Vector Analysis

Priority 1 vector operations.

Most overlay operations already exist:

- Dissolve: `dissolve_gpd`
- Clip: `clip_vector`
- Erase: `overlay_gpd` with `how="difference"`
- Union: `overlay_gpd` with `how="union"`
- Symmetrical difference: `overlay_gpd` with `how="symmetric_difference"`
- Identity: `overlay_gpd` with `how="identity"`
- Spatial join: `sjoin_gpd`
- Nearest spatial join: `sjoin_nearest_gpd`

New in 0.18.0:

- [split_vector](split_vector.md)
