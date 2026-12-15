# SDG9-HND-NETWORKS 1.3.0 — release notes (2026-12-14)

This release makes the bridge names in charts, posters and the viewer honest about where they
come from.

**What changed for the reader**
- A bridge with no name of its own, over water, is now described by its street and the water
  below it, e.g. *Bulevar del Este sobre Río Chamelecón*, in italics. These are descriptions, not
  names, and are never written to OpenStreetMap.
- When the water has no name, its kind is given: *Calle 5 sobre una quebrada*.
- When the bridge has no street name either: *Puente sin nombre sobre un drenaje*.
- Road reference numbers (such as 2822) are no longer shown as if they were street names.
- Long names wrap onto two lines in the top-bridges chart instead of being cut off.

**What did not change**
- The naming order (corrections → bridge:name → OSM "Puente …" names → descriptive → fallback →
  unnamed) and the `name_source` values.
- Betweenness values and rankings.

**Known gaps**
- San Pedro Sula has no corrections CSV yet: no source for local bridge names has been found.
  Names come from OpenStreetMap or are descriptive until one is.
- Bridges that cross water with no mapped water within 150 m keep "Unnamed bridge"; they are
  listed in the run's provenance warnings so they can be checked on OSM.
## What's new

**Names for unnamed bridges over water.** Many bridges in OpenStreetMap have no name of their own.
Until a real name is found, the bridge map, the bridge table and the viewer now describe them by the
street and the water below:

- *aka Puente Avenida Juan Pablo II sobre Río Choluteca*
- *aka Puente Calle 5 sobre quebrada* (the stream has no name in OSM)

Real names always win: the corrections CSV, `bridge:name` and OSM names that already read as a
bridge ("Puente …") are never replaced. Each bridge records how it was named (`name_source`:
correction, bridge:name, osm_name, aka, fallback, unnamed), so readers can tell official names from
descriptions. "aka" labels are not written to OpenStreetMap. When a real name is confirmed, add it to
the city's corrections CSV with its source.

Bridges over a road or a ravine keep "Bridge on {street}" for now.

**Colours from the palette.** Text colours, and the theme's background, ink and muted colours, can
now be taken from the theme palette and made lighter or darker:

```yaml
themes:
  backbone:
    background: {from: palette:1, darker: 0.7}
poster:
  width_in: 18                       # poster size
  text:
    title:    {size: 42, color: palette:-1}
    subtitle: {color: {from: palette:5, darker: 0.2}}
    credits:  {color: muted}
```

**Text styles in the config.** Title, subtitle, how-to-read line and footer (stats, credits,
signature) now take their size and colour from `poster.text` (and `bridges.text` for the bridge
map), with light and dark colours. The cities poster gets `title_color`, `subtitle_color` and `footer_color` next to its sizes; there
`palette:N` means the N-th city's colour, so a title can match Tegucigalpa or San Pedro Sula. Without these keys the posters look as before.

## Upgrade

Partial update — replace these files:

- `scripts/present/bridge_names.py`
- `scripts/present/bridges.py`
- `scripts/present/poster.py`
- `scripts/present/viewer.py`
- `scripts/present/poster_cities.py`
- `scripts/present/prov.py`
- `scripts/present/graphs.py`
- `scripts/present/palette.py`
- `config/present_TEMPLATE.yaml`
- `config/poster_cities.yaml`
- `CHANGELOG.md` (and add this file)

City configs need no change. To change the wording, set `bridges.names.water_label` (e.g.
`"aka Bridge on {street} over {water}"`). Rerun `present.py` for each city to refresh
`bridge_groups_<ID>.csv`, then `poster_cities.py` for the cities poster.

## Check

Water names come from the `bridges.water` layer. The OSM waterways export carries `name` and
`waterway`; HydroRIVERS has no names, so with HydroRIVERS only, labels fall back to the water type.
