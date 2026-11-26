[![CI](https://github.com/DiamondLightSource/dls-bakeout-aa-viewer/actions/workflows/ci.yml/badge.svg)](https://github.com/DiamondLightSource/dls-bakeout-aa-viewer/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/DiamondLightSource/dls-bakeout-aa-viewer/branch/main/graph/badge.svg)](https://codecov.io/gh/DiamondLightSource/dls-bakeout-aa-viewer)
[![PyPI](https://img.shields.io/pypi/v/dls-bakeout-aa-viewer.svg)](https://pypi.org/project/dls-bakeout-aa-viewer)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://www.apache.org/licenses/LICENSE-2.0)

# dls_bakeout_aa_viewer

View archived bakeout data by **vessel** rather than by rack.

The DEB bakeout racks (BK01B/02B/03B) archive PVs named after the rack. The
operator records the vessel being baked in `BKxxB-VA-PLC-01:GIRDER_CELL` and
`:GIRDER_TYPE`; this tool searches those on the archiver for a chosen cell and
girder type, lists every period that vessel was on bake (and on which rack),
and plots the rack's pressures and PID temperatures for the chosen period.

What            | Where
:---:           | :---:
Source          | <https://github.com/DiamondLightSource/dls-bakeout-aa-viewer>
PyPI            | `pip install dls-bakeout-aa-viewer`
Releases        | <https://github.com/DiamondLightSource/dls-bakeout-aa-viewer/releases>

```
uvx dls-bakeout-aa-viewer           # against archappl6064
uvx dls-bakeout-aa-viewer --demo    # generated data, no archiver needed
```

From a checkout: `uv run dls-bakeout-aa-viewer [--demo]`.

In the plot: mouse wheel / drag zooms and pans time (each Y axis autoscales to
what is visible), the cursor readout on the left shows every plotted PV at the
mouse position, and the data can be exported as CSV or PNG.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the full behaviour.
