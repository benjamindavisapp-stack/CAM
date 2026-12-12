#!/usr/bin/env python3
"""Build CAM tool libraries for a Genmitsu 3030-PROVer with a 710 W trim router.

One table of feeds and speeds (TOOLS + CUTS below) produces every output, so the
Fusion and VCarve numbers can never disagree:

  fusion/Genmitsu-3030-PROVer-710W.json   Fusion tool library (Manage > Tool Library > Import)
  vcarve/Genmitsu-3030-PROVer-710W.vtdb   VCarve tool database (Tool Database > Import)
  reference/feeds-and-speeds.csv          every value, one row per tool / material / strategy
  reference/feeds-and-speeds.md           printable tables, including VCarve manual entry

To change a number, edit CUTS (or the limits just below), then run:

    python3 generator/build_profiles.py

Standard library only. Inputs are inches; metric values are derived.
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB_NAME = "Genmitsu-3030-PROVer-710W"

# --------------------------------------------------------------------------------------
# Machine limits
# --------------------------------------------------------------------------------------
# The 710 W router's dial runs from about 6,500 RPM to 30,000 RPM. Nothing here asks for
# less than 8,000: a trim router has little torque at the very bottom of its range.
RPM_MIN = 8_000
RPM_MAX = 30_000
# GRBL on the 3030-PROVer clamps every move to $110/$111 (commonly 2,000-2,500 mm/min).
# 80 in/min (2,032 mm/min) stays under that, so the chipload you program is what you get.
MACHINE_MAX_FEED_IPM = 80.0
MAX_PLUNGE_IPM = 30.0
# Metals get their own ceiling for conventional cuts: a hobby frame deflects long before
# the router runs out of power.
METAL_CONV_MAX_FEED_IPM = 30.0

PLUNGE_FRACTION = {"wood": 1 / 3, "plastic": 1 / 3, "metal": 1 / 4}
RAMP_FRACTION = 0.5  # ramp / helix feed as a fraction of the conventional feed

# Stable IDs: rebuilding produces the same GUIDs, so re-importing updates instead of duplicating.
NAMESPACE = uuid.UUID("6f1d3c52-9a87-4c1e-8f0e-3030b0a71000")


def gid(*parts: object) -> str:
    return str(uuid.uuid5(NAMESPACE, "/".join(str(p) for p in parts)))


# --------------------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------------------
GROUP_WOOD = "Wood - HSS 2-flute router bits"
GROUP_PLASTIC = "Plastics - 2-flute (HDPE, G10, acrylic)"
GROUP_METAL = "Non-ferrous metals - carbide end mills (Al, brass, Cu)"

GROUPS = {
    "wood": GROUP_WOOD,
    "plastic": GROUP_PLASTIC,
    "metal": GROUP_METAL,
}

GROUP_NOTES = {
    "wood": "HSS 2-flute router bits for hardwood and softwood.",
    "plastic": "2-flute bits for HDPE, G10/FR4 and acrylic. Values assume carbide; "
    "G10 needs carbide.",
    "metal": "Carbide end mills for aluminum, brass and copper: 1/16, 1/8 and 1/4 in "
    "4-flute plus the OSG 1/4 in 2-flute. Each metal has a dry material (air blast only) "
    "and a mist-coolant material. Use 4-flutes for pockets, profiles and adaptive only: "
    "no full-width slots in aluminum or copper.",
}


@dataclass(frozen=True)
class Tool:
    key: str
    number: int
    group: str  # "wood" | "plastic" | "metal"
    name: str
    bmc: str  # Fusion body material: "hss" or "carbide"
    dc: float  # cutting diameter, in
    shank: float  # in
    loc: float  # length of cut, in
    oal: float  # overall length, in
    flutes: int
    vendor: str = "Generic"
    product_id: str = ""
    spec_note: str = ""
    dims_assumed: bool = True


TOOLS = [
    Tool("wood18", 1, "wood", '1/8" 2FL HSS router bit', "hss", 0.125, 0.125, 0.5, 1.5, 2),
    Tool("wood14", 2, "wood", '1/4" 2FL HSS router bit', "hss", 0.25, 0.25, 0.75, 2.0, 2),
    Tool("pl116", 3, "plastic", '1/16" 2FL end mill (plastics)', "carbide", 0.0625, 0.125, 0.1875, 1.5, 2),
    Tool("pl18", 4, "plastic", '1/8" 2FL end mill (plastics)', "carbide", 0.125, 0.125, 0.5, 1.5, 2),
    Tool("pl14", 5, "plastic", '1/4" 2FL end mill (plastics)', "carbide", 0.25, 0.25, 0.75, 2.5, 2),
    Tool("m116", 6, "metal", '1/16" 4FL carbide end mill', "carbide", 0.0625, 0.125, 0.1875, 1.5, 4),
    Tool("m18", 7, "metal", '1/8" 4FL carbide end mill', "carbide", 0.125, 0.125, 0.5, 1.5, 4),
    Tool("m14", 8, "metal", '1/4" 4FL carbide end mill', "carbide", 0.25, 0.25, 0.75, 2.5, 4),
    Tool(
        "osg14", 9, "metal", '1/4" 2FL OSG uncoated carbide end mill', "carbide",
        0.25, 0.25, 0.75, 2.5, 2,
        vendor="OSG USA",
        spec_note="OSG uncoated carbide, square end, center cutting, 30 deg helix, "
        "dia tolerance -0.002/+0.000 in.",
        dims_assumed=False,
    ),
]
TOOL_BY_KEY = {t.key: t for t in TOOLS}

# --------------------------------------------------------------------------------------
# Materials
# --------------------------------------------------------------------------------------
# Names are deliberately specific so they don't clash with materials already in your
# VCarve database (VCarve material names must be unique).
MATERIALS = {
    "softwood": "Softwood (pine, fir, cedar)",
    "hardwood": "Hardwood (oak, maple, walnut)",
    "hdpe": "HDPE / UHMW",
    "acrylic": "Acrylic (cast PMMA)",
    "g10": "G10 / FR4 fiberglass",
    "aluminum_dry": "Aluminum 6061 (dry)",
    "aluminum_mist": "Aluminum 6061 (mist coolant)",
    "brass_dry": "Brass 360 (dry)",
    "brass_mist": "Brass 360 (mist coolant)",
    "copper_dry": "Copper 110 (dry)",
    "copper_mist": "Copper 110 (mist coolant)",
}


def base_material(key: str) -> str:
    """'aluminum_mist' -> 'aluminum'. Chipload bands belong to the metal, not the coolant."""
    return key.split("_")[0]


# Applies to every mist material. A trim router has a brushed motor that sparks and pulls
# cooling air through its body, so what goes in the mister matters.
MIST_SAFETY = (
    "Mist: water-soluble coolant only, aimed at the cutter and away from the router's "
    "vents. No alcohol, kerosene or WD-40 in the mister: the brushed motor sparks."
)

MATERIAL_TIPS = {
    "softwood": "Burning means feed too low or RPM too high: raise feed first.",
    "hardwood": "HSS dulls fast in hardwood; burning means a dull bit or too little feed.",
    "hdpe": "Keep chips moving (vacuum or air). Melting means feed too low or RPM too high.",
    "acrylic": "Cast cuts cleaner than extruded. Melting or re-welded chips: raise feed or "
    "lower RPM; air blast helps.",
    "g10": "Abrasive, hazardous dust: vacuum plus respirator. Carbide only.",
    "aluminum_dry": "Run an air blast: recut chips weld to the flutes and snap small cutters. "
    "Climb mill. Ramp in at 2-3 deg, never plunge straight.",
    "aluminum_mist": "Turn the mist on before the first cut. Climb mill. Ramp in at 2-3 deg, "
    "never plunge straight. " + MIST_SAFETY,
    "brass_dry": "Brass cuts well dry. Chips are sharp needles: eye protection. Ramp in.",
    "brass_mist": "Mist mainly cools the part; only the 1/4 in tools run faster than dry. "
    "Chips are sharp needles: eye protection. " + MIST_SAFETY,
    "copper_dry": "The hardest case here: sharp tool, air blast, shallow passes, climb mill, "
    "ramp in. Stop if chips start sticking to the flutes. Expect burrs.",
    "copper_mist": "Turn the mist on before the first cut. Sharp tool, climb mill, ramp in. "
    "Expect burrs. " + MIST_SAFETY,
}

# How the dry and mist numbers differ, for the reference tables.
COOLANT_RULES = [
    "Feed ceilings are the same dry or wet: they come from the frame's stiffness and the "
    "router's runout, not from heat.",
    "Aluminum and copper: mist stops chips welding to the flutes, so mist passes are about "
    "1.5x as deep as dry. The 1/4 in tools also turn faster with mist (aluminum "
    "12,000 vs 10,000 RPM, copper 9,000 vs 8,000). The 1/16 and 1/8 in tools keep their "
    "RPM in aluminum, because their feed already sits at the ceiling and more RPM would "
    "only thin the chip.",
    "Copper dry is the most conservative set: shallowest passes, and lower RPM on the "
    "1/16 and 1/8 in tools.",
    "Brass: dry and mist are the same except the 1/4 in tools, which run 11,000 RPM with "
    "mist instead of 10,000.",
    "Fusion presets leave coolant off, so the G-code never sends M7: GRBL builds without "
    "mist support (the default) reject M7 with error 20 and stop the job. Switch the "
    "mister on by hand.",
]

# Sanity bands for the target chipload (in/tooth) by material and diameter. The build stops
# if a CUTS entry falls outside them, which catches typos such as 0.03 for 0.003.
CHIP_BANDS = {
    "softwood": {0.125: (0.0015, 0.004), 0.25: (0.0025, 0.007)},
    "hardwood": {0.125: (0.0012, 0.003), 0.25: (0.002, 0.006)},
    "hdpe": {0.0625: (0.001, 0.003), 0.125: (0.002, 0.006), 0.25: (0.004, 0.010)},
    "acrylic": {0.0625: (0.0007, 0.002), 0.125: (0.0015, 0.004), 0.25: (0.003, 0.006)},
    "g10": {0.0625: (0.0004, 0.0012), 0.125: (0.0008, 0.002), 0.25: (0.0012, 0.003)},
    "aluminum": {0.0625: (0.0002, 0.0005), 0.125: (0.0003, 0.001), 0.25: (0.0005, 0.002)},
    "brass": {0.0625: (0.00015, 0.0005), 0.125: (0.0003, 0.001), 0.25: (0.0005, 0.0018)},
    "copper": {0.0625: (0.00015, 0.0004), 0.125: (0.0003, 0.0008), 0.25: (0.0004, 0.0015)},
}


# --------------------------------------------------------------------------------------
# Cutting data
# --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Cut:
    """Inputs for one tool in one material. All lengths in inches.

    rpm     one speed per tool and material, because the router speed is a hand dial
    chip    target chip thickness per tooth (in)
    doc     depth per pass for slots, pockets and profiles (VCarve "Pass Depth")
    woc     pocket stepover; None means 40% of diameter (25% for 4-flutes in metal)
    a_doc   adaptive clearing max stepdown (Fusion only)
    a_woc   adaptive optimal load as a fraction of diameter
    a_cap   adaptive feed ceiling, in/min
    """

    rpm: int
    chip: float
    doc: float
    a_doc: float
    woc: float | None = None
    a_woc: float = 0.15
    a_cap: float = MACHINE_MAX_FEED_IPM


CUTS: dict[tuple[str, str], Cut] = {
    # Wood, HSS 2-flute router bits
    ("wood18", "softwood"): Cut(16_000, 0.0020, doc=0.0625, a_doc=0.125),
    ("wood18", "hardwood"): Cut(16_000, 0.0016, doc=0.047, a_doc=0.094),
    ("wood14", "softwood"): Cut(12_000, 0.0030, doc=0.125, a_doc=0.25),
    ("wood14", "hardwood"): Cut(12_000, 0.0025, doc=0.094, a_doc=0.1875),
    # Plastics, 2-flute
    ("pl116", "hdpe"): Cut(16_000, 0.0015, doc=0.031, a_doc=0.0625, a_cap=50),
    ("pl116", "acrylic"): Cut(18_000, 0.0010, doc=0.020, a_doc=0.047, a_cap=50),
    ("pl116", "g10"): Cut(20_000, 0.0006, doc=0.0156, a_doc=0.031, a_woc=0.10, a_cap=40),
    ("pl18", "hdpe"): Cut(13_000, 0.0030, doc=0.0625, a_doc=0.125),
    ("pl18", "acrylic"): Cut(16_000, 0.0020, doc=0.047, a_doc=0.094),
    ("pl18", "g10"): Cut(18_000, 0.0012, doc=0.031, a_doc=0.0625, a_woc=0.10),
    ("pl14", "hdpe"): Cut(8_000, 0.0050, doc=0.125, a_doc=0.25),
    ("pl14", "acrylic"): Cut(10_000, 0.0035, doc=0.094, a_doc=0.1875),
    ("pl14", "g10"): Cut(12_000, 0.0018, doc=0.0625, a_doc=0.125, a_woc=0.10),
    # Metals. Dry = air blast only; mist = water-soluble mist coolant. See COOLANT_RULES.
    # The a_cap ceilings match dry and wet: they're set by the frame and runout.
    # 1/16" 4-flute carbide
    ("m116", "aluminum_dry"): Cut(20_000, 0.00025, doc=0.003, a_doc=0.025, a_woc=0.10, a_cap=30),
    ("m116", "aluminum_mist"): Cut(20_000, 0.00025, doc=0.005, a_doc=0.0375, a_woc=0.10, a_cap=30),
    ("m116", "brass_dry"): Cut(20_000, 0.00020, doc=0.004, a_doc=0.031, a_woc=0.10, a_cap=30),
    ("m116", "brass_mist"): Cut(20_000, 0.00020, doc=0.004, a_doc=0.031, a_woc=0.10, a_cap=30),
    ("m116", "copper_dry"): Cut(16_000, 0.00020, doc=0.002, a_doc=0.0175, a_woc=0.10, a_cap=25),
    ("m116", "copper_mist"): Cut(20_000, 0.00020, doc=0.003, a_doc=0.025, a_woc=0.10, a_cap=25),
    # 1/8" 4-flute carbide
    ("m18", "aluminum_dry"): Cut(16_000, 0.00040, doc=0.0065, a_doc=0.050, a_woc=0.08, a_cap=40),
    ("m18", "aluminum_mist"): Cut(16_000, 0.00040, doc=0.010, a_doc=0.075, a_woc=0.08, a_cap=40),
    ("m18", "brass_dry"): Cut(16_000, 0.00040, doc=0.008, a_doc=0.0625, a_woc=0.08, a_cap=40),
    ("m18", "brass_mist"): Cut(16_000, 0.00040, doc=0.008, a_doc=0.0625, a_woc=0.08, a_cap=40),
    ("m18", "copper_dry"): Cut(12_000, 0.00035, doc=0.004, a_doc=0.035, a_woc=0.08, a_cap=35),
    ("m18", "copper_mist"): Cut(14_000, 0.00035, doc=0.006, a_doc=0.050, a_woc=0.08, a_cap=35),
    # 1/4" 4-flute carbide
    ("m14", "aluminum_dry"): Cut(10_000, 0.00060, doc=0.010, a_doc=0.100, a_woc=0.08, a_cap=45),
    ("m14", "aluminum_mist"): Cut(12_000, 0.00060, doc=0.015, a_doc=0.150, a_woc=0.08, a_cap=45),
    ("m14", "brass_dry"): Cut(10_000, 0.00060, doc=0.0125, a_doc=0.125, a_woc=0.08, a_cap=45),
    ("m14", "brass_mist"): Cut(11_000, 0.00060, doc=0.0125, a_doc=0.125, a_woc=0.08, a_cap=45),
    ("m14", "copper_dry"): Cut(8_000, 0.00050, doc=0.007, a_doc=0.070, a_woc=0.08, a_cap=40),
    ("m14", "copper_mist"): Cut(9_000, 0.00050, doc=0.010, a_doc=0.100, a_woc=0.08, a_cap=40),
    # OSG 1/4" 2-flute uncoated carbide
    ("osg14", "aluminum_dry"): Cut(10_000, 0.0011, doc=0.010, a_doc=0.100, a_woc=0.10, a_cap=45),
    ("osg14", "aluminum_mist"): Cut(12_000, 0.0011, doc=0.015, a_doc=0.150, a_woc=0.10, a_cap=45),
    ("osg14", "brass_dry"): Cut(10_000, 0.0009, doc=0.0125, a_doc=0.125, a_woc=0.10, a_cap=45),
    ("osg14", "brass_mist"): Cut(11_000, 0.0009, doc=0.0125, a_doc=0.125, a_woc=0.10, a_cap=45),
    ("osg14", "copper_dry"): Cut(8_000, 0.0008, doc=0.007, a_doc=0.070, a_woc=0.10, a_cap=40),
    ("osg14", "copper_mist"): Cut(9_000, 0.0008, doc=0.010, a_doc=0.100, a_woc=0.10, a_cap=40),
}


# --------------------------------------------------------------------------------------
# Derived values
# --------------------------------------------------------------------------------------
def chip_thinning_factor(woc: float, dia: float) -> float:
    """Radial chip thinning: below 50% engagement the real chip is thinner than the feed per
    tooth, so adaptive feeds are raised to keep the chip at its target thickness."""
    ae = woc / dia
    if ae >= 0.5:
        return 1.0
    return 1.0 / math.sqrt(1.0 - (1.0 - 2.0 * ae) ** 2)


def round_feed(ipm: float) -> float:
    return round(ipm) if ipm >= 10 else round(ipm * 2) / 2


@dataclass
class Strategy:
    kind: str  # "conventional" | "adaptive"
    label: str
    rpm: int
    fz: float  # programmed feed per tooth, in
    chip_actual: float  # resulting chip thickness, in
    feed: float  # in/min
    plunge: float  # in/min
    ramp: float  # in/min
    doc: float  # in
    woc: float  # in
    sfm: float
    limited_by: str = ""


@dataclass
class Row:
    tool: Tool
    material: str
    cut: Cut
    conv: Strategy = field(init=False)
    adapt: Strategy = field(init=False)

    def __post_init__(self) -> None:
        t, c = self.tool, self.cut
        sfm = math.pi * t.dc * c.rpm / 12.0
        z = t.flutes

        # Conventional: slots, pockets, profiles. No chip-thinning credit, because the first
        # pass of a profile or pocket is a full-width slot.
        if c.woc is not None:
            woc = c.woc
        elif t.group == "metal" and z >= 4:
            woc = 0.25 * t.dc
        else:
            woc = 0.40 * t.dc
        cap = METAL_CONV_MAX_FEED_IPM if t.group == "metal" else MACHINE_MAX_FEED_IPM
        raw = c.rpm * z * c.chip
        limited = ""
        if raw > cap:
            raw, limited = cap, f"feed capped at {cap:g} in/min"
        feed = round_feed(raw)
        plunge = round_feed(min(feed * PLUNGE_FRACTION[t.group], MAX_PLUNGE_IPM))
        ramp = round_feed(feed * RAMP_FRACTION)
        conv_label = "Pocket / profile" if (t.group == "metal" and z >= 4) else "Slot / pocket / profile"
        self.conv = Strategy(
            "conventional", conv_label, c.rpm, feed / (c.rpm * z), feed / (c.rpm * z),
            feed, plunge, ramp, c.doc, woc, sfm, limited,
        )

        # Adaptive (Fusion only): light radial engagement, deep axial cut, faster feed.
        a_woc = c.a_woc * t.dc
        ctf = chip_thinning_factor(a_woc, t.dc)
        a_cap = min(c.a_cap, MACHINE_MAX_FEED_IPM)
        a_raw = c.rpm * z * c.chip * ctf
        a_limited = ""
        if a_raw > a_cap:
            a_raw, a_limited = a_cap, f"feed capped at {a_cap:g} in/min"
        a_feed = round_feed(a_raw)
        a_fz = a_feed / (c.rpm * z)
        self.adapt = Strategy(
            "adaptive", "Adaptive clearing", c.rpm, a_fz, a_fz / ctf, a_feed,
            plunge, ramp, c.a_doc, a_woc, sfm, a_limited,
        )

    @property
    def material_name(self) -> str:
        return MATERIALS[self.material]


def build_rows() -> list[Row]:
    rows = []
    for t in TOOLS:
        for (key, mat), cut in CUTS.items():
            if key == t.key:
                rows.append(Row(t, mat, cut))
    return rows


def validate(rows: list[Row]) -> None:
    problems = []
    keys = {k for k, _ in CUTS}
    for t in TOOLS:
        if t.key not in keys:
            problems.append(f"{t.name}: no cutting data")
    for r in rows:
        t, c = r.tool, r.cut
        where = f"{t.name} / {r.material}"
        if not RPM_MIN <= c.rpm <= RPM_MAX:
            problems.append(f"{where}: rpm {c.rpm} outside {RPM_MIN}-{RPM_MAX}")
        lo, hi = CHIP_BANDS[base_material(r.material)][t.dc]
        if not lo <= c.chip <= hi:
            problems.append(f"{where}: chip {c.chip} outside {lo}-{hi}")
        for s in (r.conv, r.adapt):
            if s.doc > 0.9 * t.loc:
                problems.append(f"{where} {s.kind}: DOC {s.doc} exceeds 90% of LOC {t.loc}")
            if s.woc > t.dc:
                problems.append(f"{where} {s.kind}: WOC wider than tool")
            if s.feed > MACHINE_MAX_FEED_IPM:
                problems.append(f"{where} {s.kind}: feed {s.feed} above machine limit")
            if s.plunge > MAX_PLUNGE_IPM:
                problems.append(f"{where} {s.kind}: plunge {s.plunge} above limit")
        if r.adapt.chip_actual < 0.6 * c.chip:
            problems.append(f"{where}: adaptive chip {r.adapt.chip_actual:.5f} far below target (rubbing)")
    if problems:
        raise SystemExit("Cutting data failed validation:\n  " + "\n  ".join(problems))


# --------------------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------------------
MM = 25.4


def mm(x: float, nd: int = 3) -> float:
    return round(x * MM, nd)


def mmpm(ipm: float) -> int:
    return int(round(ipm * MM))


def fmt_in(x: float) -> str:
    return f"{x:.5f}".rstrip("0").rstrip(".") if x < 1 else f"{x:g}"


def fmt_feed(x: float) -> str:
    return f"{x:g}"


def dial_note(rpm: int) -> str:
    return f"Set router dial to ~{rpm:,} RPM"


def default_row(rows: list[Row], tool: Tool) -> Row:
    """Most conservative material for a tool: used when VCarve has no material selected."""
    mine = [r for r in rows if r.tool is tool]
    return min(mine, key=lambda r: (r.conv.feed, r.conv.doc))


# --------------------------------------------------------------------------------------
# Fusion tool library (JSON)
# --------------------------------------------------------------------------------------
def fusion_preset(r: Row, s: Strategy) -> dict:
    t = r.tool
    desc = (
        f"{dial_note(s.rpm)}. Target chip {fmt_in(r.cut.chip)} in/tooth"
        f"{' (actual ' + fmt_in(round(s.chip_actual, 5)) + ' at this feed)' if s.limited_by else ''}. "
        f"{'Optimal load' if s.kind == 'adaptive' else 'Stepover'} {fmt_in(round(s.woc, 5))} in, "
        f"max stepdown {fmt_in(s.doc)} in. {MATERIAL_TIPS[r.material]}"
    )
    return {
        "description": desc,
        "f_n": round(s.fz * t.flutes, 7),
        "f_z": round(s.fz, 7),
        "guid": gid("fusion-preset", t.key, r.material, s.kind),
        "n": s.rpm,
        "n_ramp": s.rpm,
        "name": f"{r.material_name} - {s.label}",
        "stepdown": round(s.doc, 4),
        "stepover": round(s.woc, 4),
        "tool-coolant": "disabled",
        "use-stepdown": True,
        "use-stepover": True,
        "v_c": round(s.sfm, 1),
        "v_f": s.feed,
        "v_f_leadIn": s.feed,
        "v_f_leadOut": s.feed,
        "v_f_plunge": s.plunge,
        "v_f_ramp": s.ramp,
        "v_f_retract": s.feed,
    }


def build_fusion(rows: list[Row]) -> dict:
    data = []
    for t in TOOLS:
        presets = []
        for r in (r for r in rows if r.tool is t):
            presets.append(fusion_preset(r, r.conv))
            presets.append(fusion_preset(r, r.adapt))
        data.append(
            {
                "BMC": t.bmc,
                "GRADE": "Mill Generic",
                "description": t.name,
                "geometry": {
                    "CSP": False,
                    "DC": t.dc,
                    "HAND": True,
                    "LB": t.loc,
                    "LCF": t.loc,
                    "NOF": t.flutes,
                    "NT": 1,
                    "OAL": t.oal,
                    "RE": 0,
                    "SFDM": t.shank,
                    "TA": 0,
                    "TP": 0,
                    "shoulder-length": t.loc,
                },
                "guid": gid("fusion-tool", t.key),
                "post-process": {
                    "break-control": False,
                    "comment": GROUPS[t.group],
                    "diameter-offset": t.number,
                    "length-offset": t.number,
                    "live": True,
                    "manual-tool-change": False,
                    "number": t.number,
                    "turret": 0,
                },
                "product-id": t.product_id,
                "product-link": "",
                "start-values": {"presets": presets},
                "type": "flat end mill",
                "unit": "inches",
                "vendor": t.vendor,
            }
        )
    return {"data": data}


# --------------------------------------------------------------------------------------
# VCarve tool database (.vtdb, SQLite)
# --------------------------------------------------------------------------------------
# Codes as stored by Vectric: tool_type 1 = End Mill; units / length_units 0 = mm;
# rate_units 1 = mm/min. Everything is written in metric because that encoding is
# confirmed from a real .vtdb; VCarve converts to inches in an inch job.
VT_END_MILL = 1
VT_MM = 0
VT_MM_PER_MIN = 1
MACHINE = {
    "id": gid("vectric-machine", "3030-prover"),
    "name": "Genmitsu 3030-PROVer (710W router)",
    "make": "SainSmart",
    "model": "Genmitsu 3030-PROVer",
    "controller_type": "GRBL",
    "dimensions_units": VT_MM,
    "max_width": 300.0,
    "max_height": 300.0,
}


def crlf(lines: list[str]) -> str:
    return "\r\n".join(lines)


def vtdb_tool_notes(rows: list[Row], t: Tool) -> str:
    d = default_row(rows, t)
    lines = [t.name + "."]
    if t.spec_note:
        lines.append(t.spec_note)
    lines.append(
        f"Dia {fmt_in(t.dc)} in, shank {fmt_in(t.shank)} in, LOC {fmt_in(t.loc)} in, OAL {fmt_in(t.oal)} in"
        + (" (typical dimensions: check against your bit)." if t.dims_assumed else ".")
    )
    lines.append(f"Tool number {t.number}. Default (no material selected) uses {d.material_name} values.")
    for r in (r for r in rows if r.tool is t):
        lines.append(f"{r.material_name}: {r.conv.rpm:,} RPM, chipload {fmt_in(r.cut.chip)} in/tooth.")
    lines.append("Router speed is a hand dial: set it to the RPM shown before each job.")
    return crlf(lines)


def vtdb_cut_notes(r: Row) -> str:
    s = r.conv
    lines = [
        f"{dial_note(s.rpm)}. Chipload {fmt_in(r.cut.chip)} in/tooth "
        f"({fmt_feed(s.feed)} in/min, {fmt_in(s.doc)} in pass depth).",
        f"Feed per 1,000 RPM: {s.feed / s.rpm * 1000:.2f} in/min. If your dial gives a "
        "different RPM, scale the feed by the same ratio.",
        MATERIAL_TIPS[r.material],
    ]
    return crlf(lines)


def build_vtdb(rows: list[Row], path: Path) -> None:
    schema = (Path(__file__).parent / "vectric_schema.sql").read_text()
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA journal_mode=DELETE")
        con.executescript(schema)
        con.execute(
            "INSERT INTO machine (id, name, make, model, controller_type, dimensions_units, "
            "max_width, max_height, support_rotary, support_tool_change, has_laser_head) "
            "VALUES (:id, :name, :make, :model, :controller_type, :dimensions_units, "
            ":max_width, :max_height, NULL, NULL, NULL)",
            MACHINE,
        )
        mat_ids = {}
        for key, name in MATERIALS.items():
            mat_ids[key] = gid("vectric-material", key)
            con.execute("INSERT INTO material (id, name) VALUES (?, ?)", (mat_ids[key], name))

        root_id = gid("vectric-group", "root")
        con.execute(
            "INSERT INTO tool_tree_entry (id, parent_group_id, sibling_order, tool_geometry_id, "
            "name, notes, expanded) VALUES (?, NULL, 0, NULL, ?, ?, 1)",
            (
                root_id,
                "Genmitsu 3030-PROVer 710W",
                crlf(
                    [
                        "Feeds and speeds for a Genmitsu 3030-PROVer with a 710 W trim router "
                        "(about 6,500-30,000 RPM, hand dial).",
                        "Starting points: run a test cut, then adjust. Feeds stay at or under "
                        f"{MACHINE_MAX_FEED_IPM:g} in/min ({mmpm(MACHINE_MAX_FEED_IPM)} mm/min).",
                        "Generated by generator/build_profiles.py.",
                    ]
                ),
            ),
        )
        group_ids = {}
        for order, (gkey, gname) in enumerate(GROUPS.items()):
            group_ids[gkey] = gid("vectric-group", gkey)
            con.execute(
                "INSERT INTO tool_tree_entry (id, parent_group_id, sibling_order, tool_geometry_id, "
                "name, notes, expanded) VALUES (?, ?, ?, NULL, ?, ?, 1)",
                (group_ids[gkey], root_id, order, gname, GROUP_NOTES[gkey]),
            )

        order_in_group: dict[str, int] = {}
        for t in TOOLS:
            geo_id = gid("vectric-geometry", t.key)
            con.execute(
                "INSERT INTO tool_geometry (id, name_format, notes, tool_type, units, diameter, "
                "num_flutes, flute_length) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (geo_id, t.name, vtdb_tool_notes(rows, t), VT_END_MILL, VT_MM, mm(t.dc, 4), t.flutes, mm(t.loc, 3)),
            )
            n = order_in_group.get(t.group, 0)
            order_in_group[t.group] = n + 1
            con.execute(
                "INSERT INTO tool_tree_entry (id, parent_group_id, sibling_order, tool_geometry_id, "
                "name, notes, expanded) VALUES (?, ?, ?, ?, NULL, NULL, NULL)",
                (gid("vectric-tree", t.key), group_ids[t.group], n, geo_id),
            )

            mine = [r for r in rows if r.tool is t]
            entries = [(r, mat_ids[r.material], r.material) for r in mine]
            entries.append((default_row(rows, t), None, "default"))
            for r, mat_id, tag in entries:
                s = r.conv
                cd_id = gid("vectric-cutting", t.key, tag)
                con.execute(
                    "INSERT INTO tool_cutting_data (id, rate_units, feed_rate, plunge_rate, "
                    "spindle_speed, spindle_dir, stepdown, stepover, length_units, tool_number, notes) "
                    "VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
                    (
                        cd_id, VT_MM_PER_MIN, float(mmpm(s.feed)), float(mmpm(s.plunge)), s.rpm,
                        mm(s.doc), mm(s.woc), VT_MM, t.number, vtdb_cut_notes(r),
                    ),
                )
                con.execute(
                    "INSERT INTO tool_entity (id, material_id, machine_id, tool_geometry_id, "
                    "tool_cutting_data_id) VALUES (?, ?, ?, ?, ?)",
                    (gid("vectric-entity", t.key, tag), mat_id, MACHINE["id"], geo_id, cd_id),
                )
        con.commit()
        con.execute("VACUUM")
    finally:
        con.close()


# --------------------------------------------------------------------------------------
# Reference tables
# --------------------------------------------------------------------------------------
CSV_FIELDS = [
    "tool_number", "tool", "group", "tool_material", "flutes", "dia_in", "material", "strategy",
    "rpm", "sfm", "chip_target_in", "fz_programmed_in", "chip_actual_in", "feed_ipm", "feed_mm_min",
    "plunge_ipm", "plunge_mm_min", "ramp_ipm", "doc_in", "doc_mm", "woc_in", "woc_mm", "woc_pct",
    "feed_per_1000rpm_ipm", "limited_by", "tips",
]


def write_csv(rows: list[Row], path: Path) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for r in rows:
            t = r.tool
            for s in (r.conv, r.adapt):
                w.writerow(
                    {
                        "tool_number": t.number,
                        "tool": t.name,
                        "group": GROUPS[t.group],
                        "tool_material": t.bmc.upper(),
                        "flutes": t.flutes,
                        "dia_in": t.dc,
                        "material": r.material_name,
                        "strategy": s.label,
                        "rpm": s.rpm,
                        "sfm": round(s.sfm),
                        "chip_target_in": r.cut.chip,
                        "fz_programmed_in": round(s.fz, 5),
                        "chip_actual_in": round(s.chip_actual, 5),
                        "feed_ipm": s.feed,
                        "feed_mm_min": mmpm(s.feed),
                        "plunge_ipm": s.plunge,
                        "plunge_mm_min": mmpm(s.plunge),
                        "ramp_ipm": s.ramp,
                        "doc_in": round(s.doc, 4),
                        "doc_mm": mm(s.doc, 2),
                        "woc_in": round(s.woc, 4),
                        "woc_mm": mm(s.woc, 2),
                        "woc_pct": round(100 * s.woc / t.dc),
                        "feed_per_1000rpm_ipm": round(s.feed / s.rpm * 1000, 2),
                        "limited_by": s.limited_by,
                        "tips": MATERIAL_TIPS[r.material],
                    }
                )


def write_markdown(rows: list[Row], path: Path) -> None:
    out = [
        "# Feeds and speeds: Genmitsu 3030-PROVer, 710 W router",
        "",
        "Generated by `generator/build_profiles.py`. Edit the tables there and rebuild; "
        "don't edit this file by hand.",
        "",
        "- **RPM** is what to set on the router's dial. One speed per tool and material, so "
        "you never change the dial between toolpaths.",
        "- **Feed / 1k RPM**: if your dial lands on a different speed, multiply this by "
        "(your RPM / 1,000) to keep the same chipload.",
        f"- Feeds stay at or under {MACHINE_MAX_FEED_IPM:g} in/min ({mmpm(MACHINE_MAX_FEED_IPM)} mm/min) "
        "so GRBL's $110/$111 limit never silently slows the cut.",
        "- **Slot / pocket / profile** values are what VCarve uses. **Adaptive** values are "
        "Fusion presets only (VCarve has no adaptive clearing).",
        "",
    ]
    for gkey, gname in GROUPS.items():
        out += [f"## {gname}", "", GROUP_NOTES[gkey], ""]
        for t in (t for t in TOOLS if t.group == gkey):
            out += [
                f"### T{t.number}: {t.name}",
                "",
                f"{t.bmc.upper()}, {t.flutes} flutes, dia {fmt_in(t.dc)} in, shank {fmt_in(t.shank)} in, "
                f"LOC {fmt_in(t.loc)} in, OAL {fmt_in(t.oal)} in"
                + (" *(typical dimensions: check your bit)*" if t.dims_assumed else "")
                + (f". {t.spec_note}" if t.spec_note else ""),
                "",
                "| Material | Strategy | RPM | Feed in/min (mm/min) | Plunge in/min | Ramp in/min "
                "| Depth/pass in (mm) | Stepover in (mm, %) | Chip in/tooth | Feed / 1k RPM |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
            for r in (r for r in rows if r.tool is t):
                for s in (r.conv, r.adapt):
                    chip = fmt_in(round(s.chip_actual, 5))
                    if s.limited_by:
                        chip += "*"
                    out.append(
                        f"| {r.material_name} | {s.label} | {s.rpm:,} | {fmt_feed(s.feed)} ({mmpm(s.feed)}) "
                        f"| {fmt_feed(s.plunge)} | {fmt_feed(s.ramp)} | {fmt_in(s.doc)} ({mm(s.doc, 2):g}) "
                        f"| {fmt_in(round(s.woc, 5))} ({mm(s.woc, 2):g}, {round(100 * s.woc / t.dc)}%) "
                        f"| {chip} | {s.feed / s.rpm * 1000:.2f} |"
                    )
            out.append("")
        out.append("\\* feed held to the machine or tool ceiling, so the chip is thinner than the target.")
        out.append("")

    out += [
        "## Dry vs mist coolant (metals)",
        "",
        *[f"- {rule}" for rule in COOLANT_RULES],
        "",
        "## Material notes",
        "",
        *[f"- **{MATERIALS[k]}**: {v}" for k, v in MATERIAL_TIPS.items()],
        "",
        "## VCarve manual entry",
        "",
        "Use this if the .vtdb import doesn't work in your VCarve version. In the Tool Database, "
        "select the material at the top, pick or create the tool (End Mill, Units: inches), and "
        "enter these values. Rates in inches/min.",
        "",
        "| # | Tool | Material | Pass depth in | Stepover in (%) | Spindle RPM | Feed in/min | Plunge in/min |",
        "|---:|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        t, s = r.tool, r.conv
        out.append(
            f"| {t.number} | {t.name} | {r.material_name} | {fmt_in(s.doc)} | "
            f"{fmt_in(round(s.woc, 5))} ({round(100 * s.woc / t.dc)}%) | {s.rpm:,} | "
            f"{fmt_feed(s.feed)} | {fmt_feed(s.plunge)} |"
        )
    out.append("")
    path.write_text("\n".join(out))


# --------------------------------------------------------------------------------------
def main() -> None:
    rows = build_rows()
    validate(rows)

    (ROOT / "fusion").mkdir(exist_ok=True)
    (ROOT / "vcarve").mkdir(exist_ok=True)
    (ROOT / "reference").mkdir(exist_ok=True)

    fusion_path = ROOT / "fusion" / f"{LIB_NAME}.json"
    fusion_path.write_text(json.dumps(build_fusion(rows), indent=2, sort_keys=True) + "\n")
    vtdb_path = ROOT / "vcarve" / f"{LIB_NAME}.vtdb"
    build_vtdb(rows, vtdb_path)
    write_csv(rows, ROOT / "reference" / "feeds-and-speeds.csv")
    write_markdown(rows, ROOT / "reference" / "feeds-and-speeds.md")

    print(f"{len(TOOLS)} tools, {len(rows)} tool/material pairs, {2 * len(rows)} Fusion presets")
    for p in (fusion_path, vtdb_path, ROOT / "reference" / "feeds-and-speeds.csv",
              ROOT / "reference" / "feeds-and-speeds.md"):
        print("  wrote", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
