# Zonal Hot/Cold Statistics — LST, NPP, SPEI

ArcPy-based pipeline that extracts monthly zonal statistics (min, max, mean,
median, std, percentiles, CV, IQR) from raster time series of Land Surface
Temperature (LST), Net Primary Productivity (NPP), and SPEI (drought index),
split by "Hot" and "Cold" zones within the study area.

Written to support panel-data construction for MSc thesis research on
climate extreme impacts on ecosystem productivity (Mediterranean open
forests), linking land surface temperature, drought severity, and vegetation
productivity at monthly resolution.

## What it does

For each month in a given year range, the script:
1. Runs `ZonalStatisticsAsTable` (ArcPy Spatial Analyst) on cleaned LST, NPP,
   and SPEI rasters against a Hot/Cold zone shapefile
2. Extracts min, max, mean, median, std, and the 10th/25th/75th/90th
   percentiles per zone
3. Computes derived statistics: coefficient of variation (CV) and
   interquartile range (IQR)
4. Reprojects SPEI rasters to match zone geometry before extraction
5. Appends results to a single panel CSV (one row per zone per month), with
   checkpointing so an interrupted run can resume without redoing completed
   months

## Requirements

- ArcGIS Pro with the Spatial Analyst extension
- Python environment with `arcpy` available (ArcGIS Pro's bundled Python)
- `pandas`, `numpy`

## Setup

Edit the config block at the top of `zonal_hotcold.py`:

```python
YEAR_START = 2016
YEAR_END   = 2025

SHAPEFILE   = r"./data/zones/Hot_ColdwithZone.shp"   # zone polygons, field "Zone"
LST_DIR     = r"./data/lst_cleaned"
NPP_DIR     = r"./data/npp_cleaned"
SPEI_DIR    = r"./data/spei"
OUTPUT_CSV  = r"./output/panel_hotcold.csv"
```

Expected input filename patterns (adjust `lst_tif()` / `npp_tif()` in the
script if yours differ):
- LST: `for{YY}{MM}lst.tif` (e.g. `for1601lst.tif`)
- NPP: `NPP{YY}{MM}.tif` (e.g. `NPP1601.tif`)
- SPEI: `spei_{YYYY}_{MM}.tif` (e.g. `spei_2016_01.tif`)

## Run

```bash
python zonal_hotcold.py
```

Output: `panel_hotcold.csv`, with one row per zone per month and columns for
each statistic per variable (e.g. `LST_mean`, `NPP_p90`, `SPEI_cv`, `SPEI_iqr`).

## Author

Reba Farzana — MSc Geo-information Science and Earth Observation for
Environmental Modelling and Management (GEM), University of Twente & Lund
University
