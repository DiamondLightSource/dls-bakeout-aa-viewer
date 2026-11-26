# dls-bakeout-aa-viewer — Requirements

## Background

We have 3 bakeout control systems for baking vacuum vessels. Their IOCs are:

- `support/DEB-BUILDER/etc/makeIocs/BK01B-VA-IOC-01.xml`
- `support/DEB-BUILDER/etc/makeIocs/BK02B-VA-IOC-01.xml`
- `support/DEB-BUILDER/etc/makeIocs/BK03B-VA-IOC-01.xml`

Over its life each bakeout rack bakes many vacuum vessel strings, but the PVs its
IOC serves (and therefore the archived PVs) are named after the rack, not the
vessel being baked.

We need to view historical data for a particular **vessel**, not a rack — e.g. all
bakeout data for the vessel going into storage-ring cell 03 on the MS girder. To
support this, two PVs are archived alongside the bakeout PVs
(`support/SR-VA/etc/makeIocs/debBakeoutRack.xml`):

```xml
<records.ai DESC="Girder cell" DTYP="EtherIP" INP="@VLVCC_01_EIP Girder_Cell" PREC="0" SCAN="1 second" record="$(dom)-VA-PLC-01:GIRDER_CELL"/>
<records.mbbi DESC="Girder type" DTYP="EtherIP" FRST="ML" FRVL="4" FVST="X" FVVL="5" INP="@VLVCC_01_EIP Girder_Type B 0" NOBT="3" ONST="SM" ONVL="1" SCAN="1 second" THST="LM" THVL="3" TWST="MS" TWVL="2" ZRST="-" ZRVL="0" record="$(dom)-VA-PLC-01:GIRDER_TYPE"/>
```

The operator sets these on the bakeout PLC during a compulsory step of the bakeout
procedure. Cell + girder type uniquely identify a vessel.

## Fixed parameters

- Racks: `BK01B`, `BK02B`, `BK03B` (`BKxxB`, xx = rack number, 2 digits).
- Archiver: `archappl6064.diamond.ac.uk`. Hard-coded; not selectable or shown in the UI.

## Functionality

### 1. Vessel selection

Two drop-downs:

- **Cell**: 1–24.
- **Girder type**: the non-zero states of `GIRDER_TYPE` — SM (1), MS (2), LM (3),
  ML (4), X (5). `-` (0) is not selectable.

### 2. Bake period list

On selection, search `BKxxB-VA-PLC-01:GIRDER_CELL` and `BKxxB-VA-PLC-01:GIRDER_TYPE`
on all three racks and list every period during which the selected vessel was on
bake, showing start, end, duration and rack.

Period rules:

- A period is a stretch where `GIRDER_CELL` == selected cell **and**
  `GIRDER_TYPE` == selected type, on one rack.
- **Search range**: from the first time the girder PVs were recorded in the
  archiver (per rack) to now.
- **Still matching now**: the period ends at "now".
- **Gaps** (disconnect / no data in the archive): merge across the gap if the
  value is the same on both sides. An explicit change of value always ends the period.
- **Debounce**: discard matches shorter than 1 minute (e.g. transient combinations
  while the operator is entering cell then type).
- No margin is added either side of a period.
- The same vessel baked again later (same or different rack) is listed as a
  separate period.

### 3. Graph view

Clicking a period opens a graph view of that period's time range for the rack that
baked the vessel. PVs are picked by checkbox, not typed — 28 checkboxes in total:

- **Pressures** (1 checkbox, plots all 4):
  `BKxxB-VA-IMG-01:P` … `BKxxB-VA-IMG-04:P` (`:P` only, not `:PLOG`)
- **Temperatures** (27 checkboxes): 9 PIDs (`PID-01` … `PID-09`) × 3, one
  checkbox per PV `BKxxB-VA-PID-nn:TMONmm`:
  - `TMON01` = Heater temp
  - `TMON02` = Vessel temp
  - `TMON03` = Air temp

  (These are `ai` records fed from `…:TMONmm:SA`; see e.g.
  `support/DEB-BUILDER/iocs/BK01B-VA-IOC-01/db/BK01B-VA-IOC-01_expanded.db`.)

Plot:

- Two Y axes on one plot: pressure (log) and temperature (linear, °C).
- Mouse-wheel zoom and pan.
- A cursor that reports the value of every plotted PV at the cursor time.
- Export: **CSV** (timestamp column + one column per plotted PV) and **PNG** of the plot.

### 4. Data retrieval

- Fetch all raw data for the period in one go (no server-side binning to start
  with). Revisit only if performance is a problem.
- Zoom/pan must work on data already in memory — fetching must not affect zoom
  responsiveness.
- For archiver lookup inspiration see `tools/dls_fast_vacuum_utils`. Use the
  archiver's JSON retrieval API directly rather than the `aa` package.

### 5. Demo mode

`--demo` runs the full UI with no archiver access: fake bake periods spread across
the three racks and plausible bake curves (pressure and temperatures). Keep it
simple.

## Packaging

- Built in this copier-template repo (`tools/dls-bakeout-aa-viewer`).
- Runs from the repo with `uv run dls-bakeout-aa-viewer [--demo]`; installable from
  PyPI and run with `uvx dls-bakeout-aa-viewer`.
- GUI stack: PySide6 pinned `pyside6-essentials>=6.9,<6.10` (6.10+ wheels need
  glibc 2.34, RHEL 8 has 2.28 — same as dls-ibek-yaml-editor), pyqtgraph for plotting.
