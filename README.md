# CAM tool libraries: Genmitsu 3030-PROVer, 710 W router

Feeds and speeds for nine bits on a Genmitsu 3030-PROVer running a 710 W trim router (hand-dial speed, roughly 6,500–30,000 RPM), packaged as a Fusion tool library and a VCarve tool database. One Python script holds every number and writes both files, so Fusion and VCarve can't drift apart.

**Status:** neither file has been opened in Fusion or VCarve yet (they were built in a Linux container that has neither program). The VCarve database matches the table layout of a real Vectric `.vtdb`, column for column. The Fusion file follows Fusion's JSON tool-library layout. If either import fails, keep the error message, because that is what's needed to fix it.

## Files

| File | What it is |
|---|---|
| `fusion/Genmitsu-3030-PROVer-710W.json` | Fusion tool library: 9 tools, 74 presets (each tool gets a slot/pocket/profile preset and an adaptive preset for every material it covers) |
| `vcarve/Genmitsu-3030-PROVer-710W.vtdb` | VCarve tool database: the same 9 tools, with cutting data stored per material |
| `reference/feeds-and-speeds.md` | Every value in tables, plus a VCarve manual-entry table |
| `reference/feeds-and-speeds.csv` | The same data for a spreadsheet |
| `generator/build_profiles.py` | The source of every number. Edit it and rerun it to change anything |
| `generator/vectric_schema.sql` | VCarve's tool-database schema, used to build the `.vtdb` |

## Tools

| # | Tool | Assumed to be | Materials |
|---|---|---|---|
| T1 | 1/8" 2-flute router bit | HSS | Softwood, hardwood |
| T2 | 1/4" 2-flute router bit | HSS | Softwood, hardwood |
| T3 | 1/16" 2-flute end mill | Carbide | HDPE/UHMW, cast acrylic, G10/FR4 |
| T4 | 1/8" 2-flute end mill | Carbide | HDPE/UHMW, cast acrylic, G10/FR4 |
| T5 | 1/4" 2-flute end mill | Carbide | HDPE/UHMW, cast acrylic, G10/FR4 |
| T6 | 1/16" 4-flute end mill | Carbide | 6061 aluminum, 360 brass, 110 copper; each dry and with mist coolant |
| T7 | 1/8" 4-flute end mill | Carbide | 6061 aluminum, 360 brass, 110 copper; each dry and with mist coolant |
| T8 | 1/4" 4-flute end mill | Carbide | 6061 aluminum, 360 brass, 110 copper; each dry and with mist coolant |
| T9 | OSG 1/4" 2-flute, uncoated carbide | Carbide | 6061 aluminum, 360 brass, 110 copper; each dry and with mist coolant |

Only T9's dimensions come from a spec sheet (3/4" length of cut, 2-1/2" overall, 1/4" shank, 30° helix, center cutting). The other eight use typical dimensions for their size; `reference/feeds-and-speeds.md` lists them. Measure your bits and correct `TOOLS` in the generator if they differ. Length of cut matters most, because it caps how deep Fusion lets a pass go.

## Importing into Fusion

1. In the Manufacture workspace, open **Manage → Tool Library**.
2. Right-click a library folder (Local works) → **Import libraries**, then choose `fusion/Genmitsu-3030-PROVer-710W.json`.
3. In an operation's **Tool** tab, pick the tool, then pick a preset such as *Aluminum 6061 (mist coolant) - Adaptive clearing*. The preset fills in spindle speed, cutting/plunge/ramp feeds, stepdown and stepover.
4. In Adaptive Clearing, check that **Optimal Load** and **Maximum Roughing Stepdown** match the preset (each preset's description lists both). Type them in if Fusion didn't carry them over.
5. Post with Autodesk's **GRBL** post. GRBL has no tool changer, so post one file per tool.

## Importing into VCarve

1. Back up your current database first. **File → Open Application Data Folder**, then copy `ToolDatabase\tools.vtdb` somewhere safe.
2. Open the **Tool Database**, use **Import** and choose `vcarve/Genmitsu-3030-PROVer-710W.vtdb`. The tools arrive in a group called *Genmitsu 3030-PROVer 710W*, with one subgroup each for wood, plastics and metals.
3. Pick the material in the Tool Database's material list; cutting data is stored per material. With no material picked, each tool uses its slowest material's values (hardwood for the router bits, G10 for the plastic bits, dry copper for the metal end mills).
4. The import also brings in eleven materials (each metal twice: dry and mist coolant) and a machine entry named *Genmitsu 3030-PROVer (710W router)*, and every tool's cutting data is filed under that machine. If the tools show up with no feeds, select that machine in the Tool Database.

Two things to know about this file:

- **Version.** It uses the tool-database schema that current Vectric releases write (migration 11.1, copied from a `.vtdb` written in 2026). An older VCarve may refuse a database newer than itself. If yours does, enter the values by hand from the manual-entry table at the bottom of `reference/feeds-and-speeds.md`, or add an export of your own `tools.vtdb` to this repo and the generator can be rebuilt against that schema.
- **Units.** Tools and rates are stored in millimetres, because that is the unit encoding I could confirm from a real Vectric file. VCarve converts them in an inch job; the Tool Database editor will show millimetres.

## Using the numbers

**RPM is a dial setting.** The router's speed is set by hand, so the S value in the G-code does nothing. Each tool and material gets one RPM for both strategies, so you set the dial once per job. SainSmart lists the router at 6,500–30,000 RPM over six dial positions, but I don't have the RPM for each position; the router's manual should. Nothing in these files asks for less than 8,000 RPM, because a trim router has very little torque at the bottom of its range.

**If your dial can't hit the listed RPM, scale the feed.** Both reference files list *feed per 1,000 RPM*. Multiply it by your actual RPM ÷ 1,000 to keep the same chipload. Example: T2 in hardwood lists 12,000 RPM at 60 in/min (5.00 per 1,000 RPM); at 10,000 RPM, run 50 in/min.

**Feeds top out at 80 in/min (2,032 mm/min).** GRBL clamps every move to `$110`/`$111` (check yours with `$$`). If those are set below 2,032 mm/min, the fastest feeds here get slowed silently and the chips get thinner. That doesn't break anything, but the bit runs hotter than the table assumes.

**Two strategies:**

- *Slot / pocket / profile* is what VCarve uses, and what Fusion's 2D Contour, Pocket and Slot use. It assumes the first pass is a full-width slot, so the feed gets no chip-thinning credit. Pocket stepover is 40% of diameter (25% for the 4-flutes in metal).
- *Adaptive clearing* is Fusion only. It uses a narrow stepover (8–15% of diameter) and a deeper stepdown, and raises the feed for radial chip thinning so the real chip stays near its target. Where that feed ran into the machine or tool ceiling, the reference table marks the chipload with `*`.

**Plunge, ramp, lead-in.** Plunge is 1/3 of the cutting feed for wood and plastic and 1/4 for metal, capped at 30 in/min. Ramp is 1/2 of the cutting feed. In metal, always ramp or helix in (Fusion: Ramp Type *Helix* at about 2°; VCarve: the *Ramp* option on the profile or pocket toolpath).

**Test first.** Run each new tool and material combination on scrap. If it chatters, reduce the depth before touching anything else; on a frame this size, chatter usually comes from deflection. If you get dust instead of chips, or the bit comes out hot, the feed is too low for the RPM, so raise the feed or lower the RPM.

## Metals on a 3030-PROVer

- Use the 4-flute end mills for pockets, profiles and adaptive, but never for full-width slots in aluminum or copper. Four flutes leave little room for chips, and packed chips snap small cutters. Cut slots with the OSG 2-flute.
- The conventional depths are small on purpose: 0.007–0.015" per pass for the 1/4" tools and 0.002–0.005" for the 1/16", depending on the metal and coolant. Adaptive goes 0.070–0.150" deep with the 1/4" tools because only 8–10% of the cutter is engaged.
- Climb mill in all three metals. Brass chips are sharp needles, so wear eye protection. Copper leaves burrs whatever you do.
- Clamp metal down mechanically. Tape and CA glue let go when a cutter grabs.
- Put the 1/16" end mills in a true 1/8" collet, not a sleeve inside the 1/4" collet. A sleeve adds runout, and runout snaps 1/16" tools sooner than feed does.

## Dry or mist coolant

Every metal comes twice: *(dry)*, meaning an air blast and nothing else, and *(mist coolant)*. Pick the material that matches your setup in VCarve's material list, or the matching preset in Fusion.

- **Aluminum and copper** gain the most from mist, because it stops chips welding to the flutes. Mist passes are about 1.5× as deep as dry, and the 1/4" tools run faster (aluminum 12,000 RPM instead of 10,000; copper 9,000 instead of 8,000). The 1/16" and 1/8" tools keep the same RPM in aluminum: their feed already sits at the ceiling the frame allows, and more RPM would only thin the chip.
- **Copper dry** is the most conservative set (shallowest passes, and lower RPM on the 1/16" and 1/8" tools). Stop if chips start sticking to the flutes.
- **Brass** cuts well dry. Dry and mist are identical except the 1/4" tools, which run 11,000 RPM with mist instead of 10,000.
- **Feed ceilings don't change with coolant.** They come from the frame's stiffness and the router's runout, not from heat.
- **Dry still needs air.** Without an air blast, recut chips weld to the flutes, and that is what snaps small end mills in aluminum.

Mist with a trim router:

- Put **water-soluble coolant** in the mister. No alcohol, kerosene or WD-40: the router has a brushed motor that sparks, and it pulls cooling air through its body. Aim the mist at the cutter, away from the router's vents.
- The Fusion presets leave coolant off, so the G-code never sends M7. GRBL builds without mist support (the default) reject M7 with error 20 and stop the job. Turn the mister on by hand before the first cut.
- Wipe the rails and screws after a wet job and keep the spoilboard dry; mist plus chips makes a grinding paste, and MDF swells when it gets wet.

If you imported the first version of these files (one aluminum, brass and copper material each, no dry/mist split), delete that VCarve group and its *Aluminum 6061*, *Brass 360* and *Copper 110* materials, and remove the old library from Fusion, before importing this one.

## If a bit turns out to be HSS

The plastic and metal values assume carbide, since it wasn't clear what those bits are made of. For HSS:

- **HDPE and acrylic:** use the table as is.
- **G10/FR4:** don't. The glass fibres wear HSS out fast; use carbide.
- **Aluminum:** keep the table's chipload, set the dial to its lowest position, and recalculate the feed as RPM × flutes × chipload.
- **Brass and copper with 1/4" HSS:** use carbide instead. The router's slowest setting is already about 425 SFM on a 1/4" tool, faster than HSS wants in these metals. The 1/8" and 1/16" HSS bits are fine at the lowest dial setting, with the feed recalculated the same way as for aluminum.

## Changing the numbers

Edit `CUTS` (one line per tool and material) or `TOOLS` in `generator/build_profiles.py`, then run:

```
python3 generator/build_profiles.py
```

Python 3, standard library only. Before writing anything, the script checks that every RPM is between 8,000 and 30,000, every chipload is inside a sanity band for its material and diameter, every depth is within 90% of the length of cut, and every feed is under its ceiling. It stops with a list of anything that fails. IDs are derived from fixed tool and material keys, so an unchanged table rebuilds into byte-identical files.
