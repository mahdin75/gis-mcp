### Geostatistics Tools

Point interpolation and variogram analysis.

Install Ordinary/Universal Kriging with:

```bash
pip install gis-mcp[geostatistics]
```

IDW, spline, and variogram tools use SciPy from the core install. Kriging needs `pykrige` and returns an install hint if that extra is missing.

- [interpolate_idw](interpolate_idw.md)
- [interpolate_spline](interpolate_spline.md)
- [interpolate_kriging](interpolate_kriging.md)
- [variogram_analysis](variogram_analysis.md)
