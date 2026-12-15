import sys
import geopandas as gpd

def to_new(code):                      # HN0501 -> HND.005.001 (same numbers, new format)
    return f"HND.{int(code[2:4]):03d}.{int(code[4:6]):03d}"

old = gpd.read_file("data/SPS/SPS_METRO.gpkg", layer="pasted_features").to_crs(32616)
new = gpd.read_file(sys.argv[1]).to_crs(32616)
for code in ["HN0501", "HN0502", "HN0511", "HN0512"]:
    a, b = old[old["admin2Pcod"] == code], new[new["adm2_pcode"] == to_new(code)]
    if a.empty or b.empty:
        print(code, "missing in", "old" if a.empty else "new"); continue
    ga, gb = a.union_all(), b.union_all()
    print(code, "->", to_new(code), b["adm2_name"].iloc[0],
          f"| area change {(gb.area - ga.area) / ga.area:+.3%}",
          f"| differs by {ga.symmetric_difference(gb).area / 1e6:.2f} km²")
