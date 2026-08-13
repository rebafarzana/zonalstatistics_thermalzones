r"""
zonal_hotcold.py
=================
Extracts zonal statistics from cleaned raster time series (LST, NPP, SPEI)
across two zones (Hot / Cold), for all months in a given year range.

Statistics computed per zone per variable:
  min, max, mean, median, std, PCT10, PCT25, PCT75, PCT90
  + derived: cv (coefficient of variation), iqr (interquartile range)

Output: one CSV row per zone per month (e.g. 2 zones x N months = 2N rows)

Author: Reba Farzana, MSc Thesis - University of Twente, ITC
"""

import os
import arcpy
from arcpy.sa import *
import numpy as np
import pandas as pd

arcpy.CheckOutExtension("Spatial")

# ============================================================
# CONFIG
# ============================================================

YEAR_START = 2016
YEAR_END   = 2025   # inclusive

# Zone shapefile with a "Zone" field (e.g. values "Hot" / "Cold")
SHAPEFILE   = r"./data/zones/Hot_ColdwithZone.shp"
ZONE_COL    = "Zone"

# Raster directories. Expected filename patterns (edit lst_tif/npp_tif below
# if yours differ):
#   LST:  for{YY}{MM}lst.tif        e.g. for1601lst.tif
#   NPP:  NPP{YY}{MM}.tif           e.g. NPP1601.tif
#   SPEI: spei_{YYYY}_{MM}.tif      e.g. spei_2016_01.tif
LST_DIR     = r"./data/lst_cleaned"
NPP_DIR     = r"./data/npp_cleaned"
SPEI_DIR    = r"./data/spei"

OUTPUT_CSV  = r"./output/panel_hotcold.csv"
SCRATCH_GDB = r"./scratch/scratch.gdb"

# Percentiles to extract (edit this list freely)
PERCENTILES = [10, 25, 75, 90]

# ============================================================
# SETUP
# ============================================================

os.makedirs(os.path.dirname(OUTPUT_CSV), exist_ok=True)

if not arcpy.Exists(SCRATCH_GDB):
    os.makedirs(os.path.dirname(SCRATCH_GDB), exist_ok=True)
    arcpy.management.CreateFileGDB(
        os.path.dirname(SCRATCH_GDB),
        os.path.basename(SCRATCH_GDB)
    )

arcpy.env.overwriteOutput = True
arcpy.env.workspace = SCRATCH_GDB

# ============================================================
# LOAD CHECKPOINT
# ============================================================

done_months = set()
if os.path.exists(OUTPUT_CSV):
    existing = pd.read_csv(OUTPUT_CSV)
    for _, row in existing.drop_duplicates(["year", "month"]).iterrows():
        done_months.add((int(row["year"]), int(row["month"])))
    print(f"Checkpoint: {len(done_months)} months already done")
else:
    print("No checkpoint - starting fresh")

# ============================================================
# HELPER FUNCTIONS
# ============================================================

def lst_tif(year, month):
    return os.path.join(LST_DIR, f"for{str(year)[2:]}{str(month).zfill(2)}lst.tif")

def npp_tif(year, month):
    return os.path.join(NPP_DIR, f"NPP{str(year)[2:]}{str(month).zfill(2)}.tif")


def _read_all_stats(tmp_table, zone_col):
    """Read MIN, MAX, MEAN, MEDIAN, STD from an ALL ZonalStatisticsAsTable result."""
    fields    = [zone_col, "MIN", "MAX", "MEAN", "MEDIAN", "STD"]
    available = {f.name.upper() for f in arcpy.ListFields(tmp_table)}
    fields    = [f for f in fields if f.upper() in available or f == zone_col]

    result = {}
    with arcpy.da.SearchCursor(tmp_table, fields) as cursor:
        for row in cursor:
            zone_name = row[0]
            result[zone_name] = {}
            for i, col in enumerate(fields[1:], start=1):
                result[zone_name][col.lower()] = row[i]
    return result


def _read_percentile_stats(tmp_table, zone_col, p):
    """Read percentile result from a PERCENTILE ZonalStatisticsAsTable result."""
    available = [f.name for f in arcpy.ListFields(tmp_table)]

    pct_field = None
    for f in available:
        fu = f.upper()
        if fu in ("PERCENTILE", "PCT") or fu.startswith("PERCENTILE") or fu.startswith("PCT"):
            pct_field = f
            break

    if pct_field is None:
        print(f"      WARNING: no percentile field found for p{p}, skipping")
        return {}

    result = {}
    with arcpy.da.SearchCursor(tmp_table, [zone_col, pct_field]) as cursor:
        for row in cursor:
            zone_name = row[0]
            if zone_name not in result:
                result[zone_name] = {}
            result[zone_name][f"p{p}"] = row[1]
    return result


def _fmt(value, decimals=2):
    """Format a numeric stat safely; return N/A if missing or not a number."""
    try:
        return f"{float(value):.{decimals}f}"
    except (TypeError, ValueError):
        return "N/A"


def zonal_full_stats(tif_path, zone_shp, zone_col, label="", reproject_sr=None):
    """
    ZonalStatisticsAsTable on a TIF:
      Pass 1 — statistics_type=ALL       -> min, max, mean, median, std
      Pass 2 — statistics_type=PERCENTILE -> p10, p25, p75, p90

    Returns dict: { zone_name: { stat_name: value, ... } }
    """
    if not os.path.exists(tif_path):
        print(f"    WARNING: {os.path.basename(tif_path)} not found")
        return {}

    try:
        raster_src = tif_path
        tmp_reproj = None
        if reproject_sr is not None:
            tmp_reproj = os.path.join(SCRATCH_GDB, "tmp_reproj")
            arcpy.management.ProjectRaster(
                tif_path, tmp_reproj, reproject_sr, "BILINEAR"
            )
            raster_src = tmp_reproj

        # ---------- pass 1: ALL stats ----------
        tmp_all = os.path.join(SCRATCH_GDB, "tmp_zonal_all")
        ZonalStatisticsAsTable(
            zone_shp, zone_col, raster_src, tmp_all,
            "DATA", "ALL"
        )
        all_stats = _read_all_stats(tmp_all, zone_col)
        arcpy.management.Delete(tmp_all)

        # ---------- pass 2: one call per percentile ----------
        pct_stats = {}
        for p in PERCENTILES:
            tmp_pct = os.path.join(SCRATCH_GDB, f"tmp_zonal_p{p}")
            ZonalStatisticsAsTable(
                zone_shp, zone_col, raster_src, tmp_pct,
                "DATA", "PERCENTILE",
                percentile_values=p
            )
            p_result = _read_percentile_stats(tmp_pct, zone_col, p)
            arcpy.management.Delete(tmp_pct)

            for zone_name, vals in p_result.items():
                if zone_name not in pct_stats:
                    pct_stats[zone_name] = {}
                pct_stats[zone_name].update(vals)

        if tmp_reproj and arcpy.Exists(tmp_reproj):
            arcpy.management.Delete(tmp_reproj)

        merged    = {}
        all_zones = set(all_stats) | set(pct_stats)
        for z in all_zones:
            merged[z] = {}
            merged[z].update(all_stats.get(z, {}))
            merged[z].update(pct_stats.get(z, {}))

        if merged:
            for z in ["Hot", "Cold"]:
                if z in merged:
                    s       = merged[z]
                    pct_str = "  ".join(
                        f"p{p}={_fmt(s.get(f'p{p}'))}" for p in PERCENTILES
                    )
                    print(
                        f"    {label} [{z}]  "
                        f"min={_fmt(s.get('min'))}  "
                        f"max={_fmt(s.get('max'))}  "
                        f"mean={_fmt(s.get('mean'))}  "
                        f"median={_fmt(s.get('median'))}  "
                        f"std={_fmt(s.get('std'))}  "
                        f"{pct_str}"
                    )
        return merged

    except Exception as e:
        print(f"    ERROR {label}: {e}")
        return {}


# ============================================================
# MAIN LOOP — all years in one run
# ============================================================

STAT_COLS = ["min", "max", "mean", "median", "std"] + [f"p{p}" for p in PERCENTILES]
SPEI_SR   = arcpy.SpatialReference(3857)

total_years  = YEAR_END - YEAR_START + 1
total_months = total_years * 12

print("=" * 60)
print(f"Zonal Stats Hot/Cold  {YEAR_START} to {YEAR_END}")
print(f"Stats : min, max, mean, median, std + percentiles {PERCENTILES}")
print(f"Derived: cv, iqr")
print(f"Target: {total_months} months  ({total_months * 2} rows)")
print("=" * 60)

months_processed = 0

for year in range(YEAR_START, YEAR_END + 1):

    print(f"\n{'=' * 60}")
    print(f"YEAR {year}")
    print(f"{'=' * 60}")

    year_done = 0

    for month in range(1, 13):

        if (year, month) in done_months:
            print(f"  Skipping {year}-{str(month).zfill(2)} (already done)")
            continue

        print(f"\n  Processing {year}-{str(month).zfill(2)} ...")

        # ---- LST ----
        lst_f = lst_tif(year, month)
        print(f"    LST: {os.path.basename(lst_f)}")
        lst_stats = zonal_full_stats(lst_f, SHAPEFILE, ZONE_COL, "LST")

        # ---- NPP ----
        if year == YEAR_START and month == 1:
            print(f"    NPP: skipped (first month) -> NaN")
            npp_stats = {}
        else:
            npp_f = npp_tif(year, month)
            print(f"    NPP: {os.path.basename(npp_f)}")
            npp_stats = zonal_full_stats(npp_f, SHAPEFILE, ZONE_COL, "NPP")

        # ---- SPEI (needs reprojection) ----
        spei_f = os.path.join(SPEI_DIR, f"spei_{year}_{str(month).zfill(2)}.tif")
        print(f"    SPEI: {os.path.basename(spei_f)}")
        spei_stats = zonal_full_stats(
            spei_f, SHAPEFILE, ZONE_COL, "SPEI",
            reproject_sr=SPEI_SR
        )

        # ---- Assemble rows ----
        new_rows = []
        for zone in ["Hot", "Cold"]:
            row = {"year": year, "month": month, "zone": zone}

            for prefix, src in [("LST", lst_stats), ("NPP", npp_stats), ("SPEI", spei_stats)]:
                zone_data = src.get(zone, {})

                for stat in STAT_COLS:
                    row[f"{prefix}_{stat}"] = zone_data.get(stat, np.nan)

                mean_val = zone_data.get("mean", np.nan)
                std_val  = zone_data.get("std",  np.nan)
                p25_val  = zone_data.get("p25",  np.nan)
                p75_val  = zone_data.get("p75",  np.nan)

                if not (np.isnan(mean_val) if isinstance(mean_val, float) else False) and mean_val != 0:
                    row[f"{prefix}_cv"] = (std_val / mean_val) * 100
                else:
                    row[f"{prefix}_cv"] = np.nan

                try:
                    row[f"{prefix}_iqr"] = (
                        p75_val - p25_val
                        if not (np.isnan(float(p75_val)) or np.isnan(float(p25_val)))
                        else np.nan
                    )
                except (TypeError, ValueError):
                    row[f"{prefix}_iqr"] = np.nan

            new_rows.append(row)

        new_df = pd.DataFrame(new_rows)
        if os.path.exists(OUTPUT_CSV):
            new_df.to_csv(OUTPUT_CSV, mode="a", header=False, index=False)
        else:
            new_df.to_csv(OUTPUT_CSV, index=False)

        done_months.add((year, month))
        months_processed += 1
        year_done += 1
        print(f"    Saved -- {year_done}/12 months done for {year}  |  {months_processed}/{total_months} total")

    print(f"\n  Year {year} finished ({year_done} new months written)")

# ---- Final summary ----
df           = pd.read_csv(OUTPUT_CSV)
months_total = df[["year", "month"]].drop_duplicates().shape[0]
print("\n" + "=" * 60)
print(f"ALL YEARS COMPLETE  ({YEAR_START}-{YEAR_END})")
print(f"Total months in CSV : {months_total} / {total_months}")
print(f"Total rows          : {len(df)}  (expected {months_total * 2})")
print(f"Columns ({len(df.columns)})       : {list(df.columns)}")
print("=" * 60)

arcpy.CheckInExtension("Spatial")
