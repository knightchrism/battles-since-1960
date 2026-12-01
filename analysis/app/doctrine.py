"""
Doctrinal thresholds and definitions used by the OAKOC tool.

Every value carries a `source`:
  * "doctrine"   - number copied from a current, public U.S. Army publication (pub + table/paragraph cited)
  * "assumption" - our analytic choice where doctrine gives no number. Adjustable in the globe UI.

Publications (verified 19 Nov 2026 from armypubs.army.mil PDFs):
  ATP 2-01.3  Intelligence Preparation of the Operational Environment, 1 Mar 2019, incl. Change 3 (15 May 2025)
              https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN43736-ATP_2-01.3-003-WEB-7.pdf
  ATP 3-34.80 Geospatial Engineering, 26 Mar 2024
              https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN40514-ATP_3-34.80-000-WEB-1.pdf

Note on wording: current doctrine (ATP 2-01.3 para 4-46) classifies terrain mobility as UNRESTRICTED /
RESTRICTED / SEVERELY RESTRICTED. "Go / slow-go / no-go" does not appear in ATP 2-01.3, ATP 3-34.80,
FM 3-90 (2023) or FM 6-0 (2022); we show it only as familiar legacy shorthand (an assumption of equivalence).
"""

PUBS = {
    "ATP 2-01.3": {
        "title": "Intelligence Preparation of the Operational Environment (Mar 2019, incl. C3 May 2025)",
        "url": "https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN43736-ATP_2-01.3-003-WEB-7.pdf",
    },
    "ATP 3-34.80": {
        "title": "Geospatial Engineering (26 Mar 2024)",
        "url": "https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN40514-ATP_3-34.80-000-WEB-1.pdf",
    },
}

# Definitions shown in the UI (quoted / closely paraphrased from the publications)
DEFINITIONS = {
    "observation": ("Observation is the condition of weather and terrain that permits a force to see ... "
                    "The highest terrain normally provides the best observation.", "ATP 2-01.3 para 4-12"),
    "dead_space": ("Dead space reflects those areas a Soldier or system cannot maintain visibility.",
                   "ATP 2-01.3 para 4-14"),
    "avenue_of_approach": ("A path used by an attacking force leading to its objective or to key terrain.",
                           "ATP 2-01.3 para 4-21 (ADP 3-90)"),
    "mobility_corridor": ("Areas that are relatively free of obstacles where a force will be canalized due to "
                          "terrain restrictions.", "ATP 2-01.3 para 4-24"),
    "key_terrain": ("An identifiable characteristic whose seizure or retention affords a marked advantage to "
                    "either combatant. ... high ground can be key terrain because it dominates an area with good "
                    "observation and fields of fire.", "ATP 2-01.3 para 4-28 (ADP 3-90)"),
    "key_terrain_urban": ("In urban areas, infrastructure (such as bridges, ... choke points, intersections ...) "
                          "can be considered key terrain. Control of a bridge may equate to control over an AA.",
                          "ATP 2-01.3 para 4-29"),
    "decisive_terrain": ("Key terrain whose seizure and retention is mandatory for successful mission "
                         "accomplishment. Commanders designate decisive terrain.", "ATP 2-01.3 para 4-34"),
    "cover": ("Protection from the effects of fires.", "ATP 2-01.3 para 4-40 (FM 3-96)"),
    "concealment": ("Protection from observation or surveillance ... trees, underbrush, tall grass, cultivated "
                    "vegetation ...", "ATP 2-01.3 para 4-41 (FM 3-96)"),
    "mcoo": ("The MCOO depicts the terrain according to the mobility classification: severely restricted, "
             "restricted, and unrestricted.", "ATP 2-01.3 paras 4-44 to 4-46"),
    "percent_slope": ("The percent of slope is the number of meters of elevation per 100 meters of horizontal "
                      "distance.", "ATP 3-34.80 para B-18"),
}

# ---------------------------------------------------------------------------------------------
# Adjustable parameters. key -> dict(value, unit, source, cite, note)
# ---------------------------------------------------------------------------------------------
DEFAULTS = {
    # --- Mobility (O-bstacles / MCOO) -------------------------------------------------------
    "slope_restricted_pct": dict(
        value=30.0, unit="% slope", source="doctrine",
        cite="ATP 2-01.3 Table B-2 (Terrain types for mechanized or armored forces): restricted 30-45 %",
        note="Mounted profile. Slope at or above this is RESTRICTED."),
    "slope_severe_pct": dict(
        value=45.0, unit="% slope", source="doctrine",
        cite="ATP 2-01.3 Table B-2: severely restricted > 45 %",
        note="Mounted profile. Slope above this is SEVERELY RESTRICTED."),
    "dismounted_slope_restricted_pct": dict(
        value=45.0, unit="% slope", source="assumption",
        cite="No dismounted slope numbers in ATP 2-01.3 / ATP 3-34.80 (para 4-37 only says steep slopes affect "
             "dismounted mobility).",
        note="Dismounted profile, analyst-adjustable."),
    "dismounted_slope_severe_pct": dict(
        value=100.0, unit="% slope", source="assumption",
        cite="No doctrinal number; 100 % = 45 degrees.",
        note="Dismounted profile, analyst-adjustable."),
    "roads_unrestricted": dict(
        value=1, unit="0/1", source="assumption",
        cite="Para 4-46 links unrestricted terrain to 'well-developed road networks'; burning OSM roads into the "
             "MCOO as unrestricted cells is our technique.",
        note="1 = OSM roads/tracks (and bridges) override slope/landcover restrictions for movement."),
    # landcover -> mobility class (0 unrestricted, 1 restricted, 2 severely restricted)
    "lc_tree_mounted": dict(value=1, unit="class", source="assumption",
        cite="Para 4-37: dense forested areas affect mounted mobility; Table B-2 vegetation criteria (trunk "
             "diameter/spacing) cannot be measured from ESA WorldCover.", note="Tree cover, mounted."),
    "lc_tree_dismounted": dict(value=0, unit="class", source="assumption",
        cite="Para 4-25: dismounted forces are less impacted in wooded areas.", note="Tree cover, dismounted."),
    "lc_wetland_mounted": dict(value=2, unit="class", source="assumption",
        cite="Para 4-37 lists swamps as obstacles to mounted mobility.", note="Wetland/mangrove, mounted."),
    "lc_wetland_dismounted": dict(value=1, unit="class", source="assumption",
        cite="Para 4-46: swamps are examples of restricted terrain for dismounted infantry.",
        note="Wetland/mangrove, dismounted."),
    "lc_builtup_mounted": dict(value=1, unit="class", source="assumption",
        cite="Para 4-37: densely populated urban areas affect mounted mobility.", note="Built-up, mounted."),
    "lc_builtup_dismounted": dict(value=0, unit="class", source="assumption", cite="Analyst choice.",
        note="Built-up, dismounted."),
    "lc_snow": dict(value=1, unit="class", source="assumption", cite="Analyst choice.", note="Snow/ice."),
    "lc_water": dict(value=2, unit="class", source="assumption",
        cite="Para 4-37: rivers and lakes are obstacles (Table B-2 stream depth/width cannot be measured here).",
        note="Permanent water (WorldCover 80) and OSM water/rivers."),
    # --- Avenues of approach (least-cost paths) -------------------------------------------
    "cost_unrestricted": dict(value=1.0, unit="relative cost", source="assumption",
        cite="Relative travel cost per cell; Table B-2 'typical speeds' 24 vs 16 vs 1 km/h would give 1 / 1.5 / 24.",
        note="Cost of crossing an unrestricted cell."),
    "cost_restricted": dict(value=3.0, unit="relative cost", source="assumption",
        cite="Analyst choice (Table B-2 speed ratio would be 1.5).", note="Cost of a restricted cell."),
    "cost_severe": dict(value=30.0, unit="relative cost", source="assumption",
        cite="Analyst choice (Table B-2 speed ratio would be 24).", note="Cost of a severely restricted cell."),
    "corridor_width_company_m": dict(value=500, unit="m", source="doctrine",
        cite="ATP 2-01.3 Table 4-2 typical mobility-corridor widths (mechanized): company 500 m", note=""),
    "corridor_width_battalion_m": dict(value=1500, unit="m", source="doctrine",
        cite="ATP 2-01.3 Table 4-2: battalion 1.5 km", note=""),
    "corridor_width_brigade_m": dict(value=3000, unit="m", source="doctrine",
        cite="ATP 2-01.3 Table 4-2: brigade 3 km", note=""),
    "corridor_width_division_m": dict(value=6000, unit="m", source="doctrine",
        cite="ATP 2-01.3 Table 4-2: division 6 km", note=""),
    # --- Cover (flat-trajectory weapons) ----------------------------------------------------
    "cover_good_slope_pct": dict(value=30.0, unit="% slope", source="doctrine",
        cite="ATP 2-01.3 Table B-3 (Cover from flat trajectory weapons): Good = slope > 30 %", note=""),
    "cover_fair_slope_pct": dict(value=10.0, unit="% slope", source="doctrine",
        cite="ATP 2-01.3 Table B-3: Fair = slope 10-30 %, Poor = < 10 %", note=""),
    "cover_good_canopy_pct": dict(value=50.0, unit="% canopy", source="doctrine",
        cite="ATP 2-01.3 Table B-3: Good = canopy closure > 50 %. Canopy is estimated as the share of WorldCover "
             "tree pixels in a 90 m window (assumption).", note=""),
    "cover_good_roof_pct": dict(value=40.0, unit="% roof", source="doctrine",
        cite="ATP 2-01.3 Table B-3: Good = roof coverage > 40 %, Fair 20-40 %, Poor < 20 %. Roof coverage is "
             "estimated as WorldCover built-up share in a 90 m window (assumption).", note=""),
    "cover_fair_roof_pct": dict(value=20.0, unit="% roof", source="doctrine", cite="ATP 2-01.3 Table B-3", note=""),
    # --- Concealment ----------------------------------------------------------------------------
    "conceal_bands_pct": dict(value=[5, 25, 50, 75], unit="% roof coverage", source="doctrine",
        cite="ATP 2-01.3 Table B-4 (Concealment from aerial detection): 0-5 none, 5-25 poor, 25-50 fair, "
             "50-75 good, 75-100 excellent.", note="Applied to built-up share (roof proxy)."),
    "conceal_bands_apply_to_canopy": dict(value=1, unit="0/1", source="assumption",
        cite="Para 4-41 says trees and vegetation conceal; applying the Table B-4 bands to tree-canopy share is our "
             "technique.", note="1 = also apply the same bands to tree canopy share."),
    "conceal_lowveg_class": dict(value=1, unit="0-4", source="assumption",
        cite="Para 4-41 lists underbrush, tall grass and cultivated vegetation; WorldCover cannot tell height, so "
             "shrub/grass/crop get 'poor' (1) by default.", note="0 none,1 poor,2 fair,3 good,4 excellent"),
    # --- Key terrain candidates -----------------------------------------------------------------
    "peak_min_prominence_m": dict(value=40.0, unit="m", source="assumption",
        cite="Approximate local prominence (peak minus lowest ground within 1 km). Analyst choice.",
        note="Minimum local prominence for a high-point candidate."),
    "peak_min_separation_m": dict(value=1000.0, unit="m", source="assumption", cite="Analyst choice.", note=""),
    "max_peak_candidates": dict(value=6, unit="count", source="assumption", cite="Analyst choice.", note=""),
}


def merged(overrides: dict | None) -> dict:
    """Return {key: value} with user overrides applied (only known keys, numeric values)."""
    out = {k: v["value"] for k, v in DEFAULTS.items()}
    for k, v in (overrides or {}).items():
        if k in out and v is not None:
            out[k] = v if isinstance(out[k], list) else float(v)
    return out
