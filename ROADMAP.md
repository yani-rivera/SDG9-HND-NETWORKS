# Roadmap

## v1 (now)
- [x] San Pedro Sula metro network (metro + 5 km buffer, k = 2000)
- [x] Tegucigalpa network (Distrito Central, k = 500), published v1
- [x] Presentation: streets, ways, intersections, gaps, graphs, posters, viewer, GPKG + CSV, provenance
- [x] Viewer with a city switch; poster with both cities in circles
- [ ] Zenodo: San Pedro Sula metro record; Tegucigalpa v1.1 (new layers, snapshot date corrected)
- [ ] GitHub Pages for the combined viewer

## v2
- [ ] Rebuild both cities the same way (same k and seed), possibly with OSMnx PBF loading (to check first)
- [ ] BASELINE_V2 fixes: edge_id in the output, provenance, closeness on/off, single-pass betweenness
- [ ] Neighbourhoods (colonias): SPS from the old DXF; Chamelecón as a zone
- [ ] Zone runs (one municipality or zone alone)
- [ ] Tag enrichment for Tegucigalpa from the same snapshot
- [ ] Water layer on the posters

## Later
- [ ] More cities, one at a time
- [ ] "Where the grid ends": street orientation entropy
- [ ] Unnamed streets: priority list for OpenStreetMap contributions (names from field knowledge or open sources, never copied from proprietary maps)
- [ ] Corridors and accessibility (next projects, building on these networks)
