# SDG9-HND-NETWORKS 1.2.0

Full details in CHANGELOG.md.

## New
- **La Ceiba:** the fourth city, a port between the Caribbean and the Nombre de Dios range
  (municipality + 5 km, k = 2000, same OSM snapshot as the other cities).
- **The sea, everywhere:** `make_sea.py` builds a sea polygon for a coastal city from the
  COD-AB country outline. The same polygon is drawn on the city poster, the bridge map, the
  cities poster and the website, always under the streets and in the colours of the theme.
- **A cities poster that grows by itself:** the title and subtitle follow the city list
  ("Four Cities, Many Paths… of San Pedro Sula, Tegucigalpa, Comayagua and La Ceiba").
- **Names of natural features** in the city circles, in quiet italic (Sierra del Merendón,
  Mar Caribe, Cordillera Nombre de Dios), in keeping with the minimalist circle style.
- **Town names that step aside:** a town name can be moved off its point, with a dot and a thin
  leader line, so it no longer covers the busiest crossings at the centre.
- **Optional terrain** (off by default): soft relief from a local DEM for single maps, with the
  DEM's origin required and recorded.

## Fixed
- On the bridge map, water areas no longer cover the streets.
- Bridges no longer blend into the rivers: the automatic bridge colour now keeps away from the
  water's blue (amber on a blue palette), so the bridges stand out where they cross the water.

## Unchanged
The published networks of San Pedro Sula, Tegucigalpa and Comayagua are not recomputed, and
inland cities look as before: the new layers only appear where they are configured.

## Licences
Code: MIT. Road data: © OpenStreetMap contributors, ODbL 1.0. Boundaries and the coastline used
for the sea: OCHA COD-AB Honduras (SINIT/SEPLAN), CC BY-IGO. Elevation (only when terrain is
used): Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018,
provided under COPERNICUS by the European Union and ESA.
