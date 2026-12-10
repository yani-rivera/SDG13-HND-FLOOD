"""Buildings on the floor-height map: how many, and which ones we know of.

Two kinds of buildings, kept apart because they mean different things:
  estimate  = footprints detected from satellite imagery (e.g. Google Open Buildings v3,
              CC BY 4.0). Every building, named or not, so they give the COUNT, but each one is
              a detection with a confidence score, not a confirmed building.
  reported  = places that people mapped in OpenStreetMap (ODbL), with a name and a type:
              schools, health centres, churches, markets, shelters... Fewer, but each is a
              place someone reported, so they are listed ONE BY ONE.

Each building takes the values of the floor map where it stands: how high to raise the floor,
the deepest water estimated there, whether each storm's outline covered it, and its height
above the nearest river. An estimate building is read at its centre; a reported footprint is
read at its worst cell (the deepest water, the highest raise, the lowest HAND), so a school
that touches the water counts as touched.

Licences: a table of OpenStreetMap places is a database derived from OSM, so it stays under
the ODbL with "© OpenStreetMap contributors"; counts and maps only need the credit.
"""

from pathlib import Path

import numpy as np

DEFAULT_CATEGORIES = {
    "education": {"amenity": ["school", "kindergarten", "college", "university"],
                  "building": ["school", "kindergarten", "college", "university"]},
    "health": {"amenity": ["hospital", "clinic", "doctors", "health_post", "pharmacy"],
               "building": ["hospital"], "healthcare": ["*"]},
    "emergency": {"amenity": ["police", "fire_station", "shelter_emergency"],
                  "emergency": ["assembly_point"], "social_facility": ["shelter"]},
    "worship": {"amenity": ["place_of_worship"],
                "building": ["church", "chapel", "cathedral", "mosque", "temple"]},
    "market": {"amenity": ["marketplace"]},
    "community": {"amenity": ["community_centre", "townhall", "social_facility",
                              "social_centre", "library"],
                  "office": ["government"]},
}

DEFAULTS = {
    "estimate": None,
    "reported": None,
    "points_layer": True,      # write every estimate building as a point in the GeoPackage
}
EST_LABELS = {                 # label and credit by kind of file, unless the config gives them
    "osm": ("OpenStreetMap buildings",
            "Building count: buildings mapped in OpenStreetMap (building=*), © OpenStreetMap "
            "contributors (ODbL); only what people have mapped, so a lower bound."),
    "other": ("Google Open Buildings v3",
              "Building count: Google Open Buildings v3 (CC BY 4.0), footprints detected from "
              "satellite imagery in May 2023, an estimate."),
}
EST_DEFAULTS = {
    "label": None, "credit": None,
    "min_confidence": 0.75,    # Google's own guidance: 0.75 and up keeps most false detections out
    "confidence_field": "confidence",
    "lon_field": "longitude", "lat_field": "latitude",   # for a CSV
    "layer": None, "where": None,
}
REP_DEFAULTS = {
    "label": "OpenStreetMap",
    "credit": "Reported places © OpenStreetMap contributors (ODbL).",
    "layers": ["points", "multipolygons"],               # for an .osm.pbf
    "categories": None,                                  # None = DEFAULT_CATEGORIES
    "where": None,
}


def buildings_config(cfg):
    b = {**DEFAULTS, **(cfg.get("buildings") or {})}
    if b["estimate"]:
        b["estimate"] = {**EST_DEFAULTS, **b["estimate"]}
        kind = "osm" if str(b["estimate"].get("path", "")).lower().endswith(".pbf") else "other"
        b["estimate"]["label"] = b["estimate"]["label"] or EST_LABELS[kind][0]
        b["estimate"]["credit"] = b["estimate"]["credit"] or EST_LABELS[kind][1]
    if b["reported"]:
        b["reported"] = {**REP_DEFAULTS, **b["reported"]}
        b["reported"]["categories"] = b["reported"]["categories"] or DEFAULT_CATEGORIES
    return b


def check_buildings(cfg):
    if not cfg.get("buildings"):
        return
    from .config import resolve
    b = buildings_config(cfg)
    if not b["estimate"] and not b["reported"]:
        raise ValueError("buildings: give estimate (footprints to count), reported "
                         "(OpenStreetMap places), or both")
    for key in ("estimate", "reported"):
        s = b[key]
        if not s:
            continue
        if not s.get("path"):
            raise ValueError(f"buildings.{key}.path: the local file to read")
        p = resolve(cfg, s["path"])
        if not Path(p).exists():
            raise ValueError(f"buildings.{key}: {p} not found")
        og = s.get("origin") or {}
        if not (og.get("name") and (og.get("url") or og.get("doi"))):
            raise ValueError(f"buildings.{key}: say where {Path(p).name} was obtained "
                             "(origin: name, url or doi, date)")
    pc = b.get("poster") or {}
    if str(pc.get("height", "chance")) not in ("chance", "mean_raise", "share", "count"):
        raise ValueError("buildings.poster.height: chance, mean_raise, share or count")
    if not 0 <= float(pc.get("colour_quantile", 0.75)) <= 1:
        raise ValueError("buildings.poster.colour_quantile must be between 0 and 1 (0.75 = the "
                         "deepest quarter)")
    from .buildings_areas import check_areas
    check_areas(cfg)
    if b["estimate"] and not 0 <= float(b["estimate"]["min_confidence"]) <= 1:
        raise ValueError("buildings.estimate.min_confidence must be between 0 and 1")
    if b["reported"]:
        cats = b["reported"]["categories"]
        if not isinstance(cats, dict) or not cats or any(
                not isinstance(v, dict) or not all(isinstance(x, list) for x in v.values())
                for v in cats.values()):
            raise ValueError("buildings.reported.categories: {category: {osm key: [values]}}, "
                             "e.g. {education: {amenity: [school]}} ('*' = any value)")


# ---------- reading ----------

def _bbox(area):
    return (float(area["west"]), float(area["south"]), float(area["east"]), float(area["north"]))


def _to_grid_xy(grid, lon, lat):
    from rasterio.warp import transform as warp_transform
    if not len(lon):
        return np.zeros(0), np.zeros(0)
    x, y = warp_transform("EPSG:4326", grid.crs, list(map(float, lon)), list(map(float, lat)))
    return np.asarray(x), np.asarray(y)


def _src_bbox(src, bbox, layer=None):
    """The area's lon/lat box in the file's own CRS (pyogrio filters in the file's CRS)."""
    import pyogrio
    from rasterio.warp import transform_bounds
    crs = pyogrio.read_info(src, layer=layer).get("crs") or "EPSG:4326"
    if str(crs).upper() in ("EPSG:4326", "OGC:CRS84"):
        return bbox, "EPSG:4326"
    return transform_bounds("EPSG:4326", crs, *bbox), crs


def read_estimate(cfg, area, s):
    """Centres (lon, lat) and confidence of the footprints in the area's box.
    A CSV with lon/lat columns (the HDX / Google file, read in chunks) or any vector file."""
    from .config import resolve
    path = Path(resolve(cfg, s["path"]))
    w, so, e, n = _bbox(area)
    mc = float(s["min_confidence"])
    name = path.name.lower()
    if name.endswith(".pbf"):               # OpenStreetMap: every way/relation tagged building=*
        import pyogrio
        import shapely
        where = "building IS NOT NULL" + (f" AND ({s['where']})" if s.get("where") else "")
        _, _, wkb, _ = pyogrio.raw.read(str(path), layer="multipolygons", bbox=(w, so, e, n),
                                        where=where, columns=[])
        c = shapely.get_coordinates(shapely.point_on_surface(shapely.from_wkb(wkb)))
        lon, lat = c[:, 0], c[:, 1]
        keep = (lon >= w) & (lon <= e) & (lat >= so) & (lat <= n)
        return lon[keep], lat[keep], np.full(int(keep.sum()), np.nan)
    if name.endswith((".csv", ".csv.gz", ".csv.zip")):
        import pandas as pd
        cf = s["confidence_field"]
        cols = [s["lon_field"], s["lat_field"]] + ([cf] if cf else [])
        parts = []
        for ch in pd.read_csv(path, usecols=cols, chunksize=500_000):
            lon, lat = ch[s["lon_field"]].to_numpy(float), ch[s["lat_field"]].to_numpy(float)
            keep = (lon >= w) & (lon <= e) & (lat >= so) & (lat <= n)
            if cf:
                keep &= ch[cf].to_numpy(float) >= mc
            parts.append(np.column_stack([lon[keep], lat[keep],
                                          ch[cf].to_numpy(float)[keep] if cf
                                          else np.full(keep.sum(), np.nan)]))
        a = np.concatenate(parts) if parts else np.zeros((0, 3))
        return a[:, 0], a[:, 1], a[:, 2]
    import pyogrio
    import shapely
    from rasterio.warp import transform as warp_transform
    src = str(path)
    box, crs = _src_bbox(src, (w, so, e, n), s.get("layer"))
    kw = {"bbox": box}
    if s.get("layer"):
        kw["layer"] = s["layer"]
    if s.get("where"):
        kw["where"] = s["where"]
    meta, _, wkb, fields = pyogrio.raw.read(src, **kw)
    names = list(meta["fields"])
    cf = s["confidence_field"]
    conf = (np.asarray(fields[names.index(cf)], float) if cf in names
            else np.full(len(wkb), np.nan))
    c = shapely.get_coordinates(shapely.point_on_surface(shapely.from_wkb(wkb)))
    lon, lat = c[:, 0], c[:, 1]
    if crs != "EPSG:4326" and len(lon):
        lon, lat = (np.asarray(v) for v in warp_transform(crs, "EPSG:4326", list(lon), list(lat)))
    keep = np.isnan(conf) | (conf >= mc)
    keep &= (lon >= w) & (lon <= e) & (lat >= so) & (lat <= n)
    return lon[keep], lat[keep], conf[keep]


def parse_other_tags(text):
    """OSM 'other_tags' as GDAL writes it: "amenity"=>"school","name:es"=>"..." -> dict."""
    out = {}
    if not text:
        return out
    import re
    for k, v in re.findall(r'"((?:[^"\\]|\\.)*)"=>"((?:[^"\\]|\\.)*)"', str(text)):
        out[k.replace('\\"', '"')] = v.replace('\\"', '"')
    return out


def category_of(tags, categories):
    for cat, rules in categories.items():
        for key, values in rules.items():
            v = tags.get(key)
            if v and ("*" in values or v in values):
                return cat, f"{key}={v}"
    return None, None


def read_reported(cfg, area, s):
    """OpenStreetMap places of the chosen categories in the area's box: one dict per place,
    with its shapely geometry (lon/lat). Points that fall inside a footprint of the same
    category are dropped (the same school mapped twice)."""
    import pyogrio
    import shapely
    from .config import resolve
    path = Path(resolve(cfg, s["path"]))
    src = str(path)
    bbox = _bbox(area)
    if path.name.lower().endswith(".pbf"):
        layers = s["layers"]
    elif s.get("layer"):
        layers = [s["layer"]]
    else:                         # e.g. a GeoPackage saved from the .pbf: the same layer names
        have = [str(x) for x in pyogrio.list_layers(src)[:, 0]]
        layers = [x for x in s["layers"] if x in have] or have[:1]
    places = []
    for layer in layers:
        box, crs = (_src_bbox(src, bbox, layer) if not src.lower().endswith(".pbf")
                    else (bbox, "EPSG:4326"))
        kw = {"layer": layer, "bbox": box}
        if s.get("where"):
            kw["where"] = s["where"]
        meta, _, wkb, fields = pyogrio.raw.read(src, **kw)
        names = list(meta["fields"])
        geoms = shapely.from_wkb(wkb)
        if crs != "EPSG:4326" and len(geoms):
            from rasterio.warp import transform as warp_transform
            co = shapely.get_coordinates(geoms)
            x, y = warp_transform(crs, "EPSG:4326", co[:, 0].tolist(), co[:, 1].tolist())
            geoms = shapely.set_coordinates(geoms.copy(), np.column_stack([x, y]))
        for i, g in enumerate(geoms):
            if g is None or g.is_empty:
                continue
            row = {nm: fields[j][i] for j, nm in enumerate(names)}
            tags = parse_other_tags(row.get("other_tags"))
            tags.update({k: str(v) for k, v in row.items()
                         if k not in ("other_tags",) and v not in (None, "")
                         and not (isinstance(v, float) and np.isnan(v))})
            cat, why = category_of(tags, s["categories"])
            if not cat:
                continue
            if row.get("osm_way_id"):
                oid = f"way/{row['osm_way_id']}"
            elif row.get("osm_id"):
                oid = (f"relation/{row['osm_id']}" if layer == "multipolygons"
                       else f"node/{row['osm_id']}")
            else:
                oid = f"{layer}/{i + 1}"
            places.append({"osm_id": oid, "name": tags.get("name", ""), "category": cat,
                           "tag": why, "geom": shapely.make_valid(g)})
    # the same place as a point and as a footprint: keep the footprint
    polys = [p for p in places if p["geom"].geom_type in ("Polygon", "MultiPolygon")]
    if polys:
        tree = shapely.STRtree([p["geom"] for p in polys])
        kept = []
        for p in places:
            if p["geom"].geom_type == "Point":
                hit = tree.query(p["geom"], predicate="intersects")
                if any(polys[j]["category"] == p["category"] for j in hit):
                    continue
            kept.append(p)
        places = kept
    lon, lat = bbox[0::2], bbox[1::2]
    return [p for p in places
            if lon[0] <= p["geom"].representative_point().x <= lon[1]
            and lat[0] <= p["geom"].representative_point().y <= lat[1]]


# ---------- values on the grid ----------

def cell_index(grid, x, y):
    """(row, col, inside) of map coordinates."""
    t = grid.transform
    col = np.floor((np.asarray(x) - t.c) / t.a).astype(int)
    row = np.floor((np.asarray(y) - t.f) / t.e).astype(int)
    inside = (row >= 0) & (row < grid.height) & (col >= 0) & (col < grid.width)
    return np.clip(row, 0, grid.height - 1), np.clip(col, 0, grid.width - 1), inside


def footprint_worst(grid, geoms_xy, fields):
    """Per footprint (map coordinates): max of 'max' fields, min of 'min' fields over the cells
    it touches. fields = {name: (array, 'max'|'min')}. Returns {name: values}, touched (bool)."""
    from rasterio.features import rasterize
    from scipy import ndimage
    n = len(geoms_xy)
    out = {k: np.full(n, np.nan, "float32") for k in fields}
    if not n:
        return out, np.zeros(0, bool)
    lab = rasterize(((g, i + 1) for i, g in enumerate(geoms_xy)), out_shape=grid.shape,
                    transform=grid.transform, fill=0, dtype="int32", all_touched=True)
    idx = np.arange(1, n + 1)
    touched = np.bincount(lab.ravel(), minlength=n + 1)[1:] > 0
    for k, (arr, how) in fields.items():
        a = np.where(np.isfinite(arr), arr, -np.inf if how == "max" else np.inf)
        f = ndimage.maximum if how == "max" else ndimage.minimum
        v = np.asarray(f(a, lab, idx), "float32")
        out[k] = np.where(np.isfinite(v), v, np.nan)
    return out, touched


def _event_state(res, row, col, inside, worst=None):
    """'yes' (inside that storm's outline), 'no' (mapped, dry) or 'not mapped', per event."""
    out = {}
    for k, r in enumerate(res):
        fl = r["flood"][row, col] & inside
        mp = r["mapped"][row, col] & inside
        if worst is not None:
            fl = fl | worst[f"flood{k}"]
            mp = mp | worst[f"mapped{k}"]
        out[r["id"]] = np.where(fl, "yes", np.where(mp, "no", "not mapped"))
    return out


def storm_of(cfg):
    """{event id: storm}: outlines of the same storm (e.g. Sara on 16 and 22 November) share
    a storm, from depth.events[].storm (default: the event's own id)."""
    return {str(e["id"]): str(e.get("storm") or e["id"])
            for e in (cfg.get("depth") or {}).get("events") or []}


def storm_counts(state, ev_ids, storms):
    """Per building: storms that left it under water, and storms whose outline covered it
    (a storm counts once even with several outlines)."""
    names = sorted(set(storms.get(e, e) for e in ev_ids))
    n = len(next(iter(state.values()))) if state else 0
    wet, seen = np.zeros(n, "int16"), np.zeros(n, "int16")
    for st in names:
        ids = [e for e in ev_ids if storms.get(e, e) == st]
        w = np.zeros(n, bool)
        m = np.zeros(n, bool)
        for e in ids:
            w |= state[e] == "yes"
            m |= state[e] != "not mapped"
        wet += w
        seen += m
    return wet, seen, names


# ---------- the step ----------

def make_buildings(cfg, ctx, run_dir, f, rec, maxdep, which, res, hand, labels, classify):
    """Called by the floor map. Returns (output paths, record for provenance, summary)."""
    import shapely
    from .outputs import write_csv, write_gpkg
    from .provenance import file_sha256
    from .config import resolve
    b = buildings_config(cfg)
    area, grid = ctx["area"], ctx["grid"]
    aid = area["area_id"]
    edges = [float(v) for v in f["class_edges_m"]]
    outs, record, summary = [], {"sources": []}, {}
    base = run_dir / f"buildings_{aid}"
    ev_ids = [r["id"] for r in res]
    storms = storm_of(cfg)
    count_rows = []
    gpkg_layers = {}

    def class_counts(cls_vals, kind):
        counts = [int((cls_vals == i).sum()) for i in range(len(labels))]
        for lab, c in zip(labels, counts):
            count_rows.append([kind, "floor class", lab, c])
        count_rows.append([kind, "floor class", "No value (on water or outside the map)",
                           int((cls_vals < 0).sum())])
        return counts

    from .osm_extract import version_of
    versions = {}

    def source_record(kind, s, n):
        p = resolve(cfg, s["path"])
        v = versions[kind] = version_of(p)
        print(f"      {Path(p).name}: data as of {v['data_as_of'][:10]} ({v['date_from']})")
        record["sources"].append({"kind": kind, "file": Path(p).name, "sha256": file_sha256(p),
                                  "features_in_box": n, "label": s["label"], "version": v,
                                  "origin": {k: str(v) for k, v in (s.get("origin") or {}).items()
                                             if v is not None}})

    # --- estimate: count every footprint at its centre
    if b["estimate"]:
        s = b["estimate"]
        lon, lat, conf = read_estimate(cfg, area, s)
        x, y = _to_grid_xy(grid, lon, lat)
        row, col, inside = cell_index(grid, x, y)
        r_m = np.where(inside, rec[row, col], np.nan)
        d_m = np.where(inside, maxdep[row, col], np.nan)
        h_m = np.where(inside, hand[row, col], np.nan)
        cls = np.where(inside, classify(r_m, edges), -1)
        counts = class_counts(cls, "estimate")
        state = _event_state(res, row, col, inside)
        for eid in ev_ids:
            count_rows.append(["estimate", "under water", eid, int((state[eid] == "yes").sum())])
            count_rows.append(["estimate", "not mapped", eid,
                               int((state[eid] == "not mapped").sum())])
        wet, seen, storm_names = storm_counts(state, ev_ids, storms)
        source_record("estimate", s, len(lon))
        summary["estimate"] = {"storms": storm_names,
                               "chance_pct": round(100 * float(wet.sum()) / max(int(seen.sum()), 1),
                                                   1),"total": int(len(lon)), "raise": int(sum(counts[1:])),
                               "no_raise": counts[0],
                               "under_water": {e: int((state[e] == "yes").sum()) for e in ev_ids},
                               "classes": dict(zip(labels, counts))}
        print(f"      buildings (estimate, {s['label']}): {len(lon):,} in the box, "
              f"{sum(counts[1:]):,} where these storms say raise the floor; under water: "
              + ", ".join(f"{e} {summary['estimate']['under_water'][e]:,}" for e in ev_ids))
        if b["points_layer"] and len(lon):
            gpkg_layers["estimate"] = (shapely.points(x, y), {
                "raise_m": np.round(r_m, 2), "floor_class": np.array(
                    [labels[c] if c >= 0 else "" for c in cls], dtype=object),
                "max_depth_m": np.round(d_m, 2), "hand_m": np.round(h_m, 1),
                "confidence": np.round(conf, 3),
                "storms_under_water": wet, "storms_mapped": seen,
                **{f"under_water_{e}": state[e].astype(object) for e in ev_ids}}, "Point")
        ctx["_buildings_estimate"] = {"x": x, "y": y, "inside": inside, "raise_m": r_m,
                                      "row": row, "col": col,
                                      "wet": wet, "seen": seen, "storms": storm_names}

    # --- reported: list every OpenStreetMap place, read at its worst cell
    if b["reported"]:
        s = b["reported"]
        places = read_reported(cfg, area, s)
        source_record("reported", s, len(places))
        geoms = [p["geom"] for p in places]
        pt = [g.representative_point() for g in geoms]
        lon = np.array([q.x for q in pt])
        lat = np.array([q.y for q in pt])
        x, y = _to_grid_xy(grid, lon, lat)
        row, col, inside = cell_index(grid, x, y)
        # footprints on the map grid
        from rasterio.warp import transform_geom
        fp_i = [i for i, g in enumerate(geoms) if g.geom_type in ("Polygon", "MultiPolygon")]
        fp_xy = [shapely.geometry.shape(transform_geom("EPSG:4326", grid.crs,
                                                       shapely.geometry.mapping(geoms[i])))
                 for i in fp_i]
        fields = {"raise": (rec, "max"), "depth": (maxdep, "max"), "hand": (hand, "min")}
        for k, r in enumerate(res):
            fields[f"flood{k}"] = (r["flood"].astype("float32"), "max")
            fields[f"mapped{k}"] = (r["mapped"].astype("float32"), "max")
        worst, touched = footprint_worst(grid, fp_xy, fields)
        n = len(places)
        r_m = np.where(inside, rec[row, col], np.nan).astype("float32")
        d_m = np.where(inside, maxdep[row, col], np.nan).astype("float32")
        h_m = np.where(inside, hand[row, col], np.nan).astype("float32")
        sampled = np.array(["point"] * n, dtype=object)
        ev_worst = {f"flood{k}": np.zeros(n, bool) for k in range(len(res))}
        ev_worst.update({f"mapped{k}": np.zeros(n, bool) for k in range(len(res))})
        for j, i in enumerate(fp_i):
            if not touched[j]:
                continue
            sampled[i] = "footprint"
            for arr, key, better in ((r_m, "raise", np.fmax), (d_m, "depth", np.fmax),
                                     (h_m, "hand", np.fmin)):
                arr[i] = better(arr[i], worst[key][j])
            for k in range(len(res)):
                ev_worst[f"flood{k}"][i] = worst[f"flood{k}"][j] > 0
                ev_worst[f"mapped{k}"][i] = worst[f"mapped{k}"][j] > 0
        cls = np.where(np.isfinite(r_m), classify(r_m, edges), -1)
        state = _event_state(res, row, col, inside, ev_worst)
        counts = class_counts(cls, "reported")
        wet_r, seen_r, _ = storm_counts(state, ev_ids, storms)
        for eid in ev_ids:
            count_rows.append(["reported", "under water", eid, int((state[eid] == "yes").sum())])
            count_rows.append(["reported", "not mapped", eid,
                               int((state[eid] == "not mapped").sum())])
        # every place, the ones that need the most raising first
        order = sorted(range(n), key=lambda i: (-(r_m[i] if np.isfinite(r_m[i]) else -1),
                                                places[i]["category"], places[i]["name"]))
        rows = []
        for i in order:
            deep = (which[row[i], col[i]] if inside[i] else -1)
            rows.append([places[i]["name"], places[i]["category"], places[i]["tag"],
                         places[i]["osm_id"], f"{lon[i]:.6f}", f"{lat[i]:.6f}",
                         "" if not np.isfinite(r_m[i]) else f"{r_m[i]:.1f}",
                         labels[cls[i]] if cls[i] >= 0 else "",
                         "" if not np.isfinite(d_m[i]) else f"{d_m[i]:.2f}",
                         res[deep]["id"] if deep >= 0 else "",
                         *[state[e][i] for e in ev_ids],
                         f"{wet_r[i]}/{seen_r[i]}",
                         "" if not np.isfinite(h_m[i]) else f"{h_m[i]:.1f}", sampled[i]])
        outs.append(write_csv(f"{base}_reported.csv",
                              ["name", "category", "osm_tag", "osm_id", "lon", "lat",
                               "raise_m", "floor_class", "max_depth_m", "deepest_event",
                               *[f"under_water_{e}" for e in ev_ids], "storms_under_water_of_mapped",
                               "hand_m", "read_at"],
                              rows))
        by_cat = {}
        for i in range(n):
            c = by_cat.setdefault(places[i]["category"], {"total": 0, "raise": 0,
                                                          **{e: 0 for e in ev_ids}})
            c["total"] += 1
            c["raise"] += int(cls[i] > 0)
            for e in ev_ids:
                c[e] += int(state[e][i] == "yes")
        for cat, c in sorted(by_cat.items()):
            count_rows.append(["reported", "category total", cat, c["total"]])
            count_rows.append(["reported", "category raise the floor", cat, c["raise"]])
            for e in ev_ids:
                count_rows.append(["reported", f"category under water {e}", cat, c[e]])
        summary["reported"] = {"total": n, "raise": int(sum(counts[1:])), "no_raise": counts[0],
                               "under_water": {e: int((state[e] == "yes").sum()) for e in ev_ids},
                               "by_category": by_cat, "classes": dict(zip(labels, counts))}
        print(f"      buildings (reported, {s['label']}): {n:,} places, "
              f"{sum(counts[1:]):,} where these storms say raise the floor; "
              + ", ".join(f"{cat} {c['raise']}/{c['total']}" for cat, c in sorted(by_cat.items())))
        if n:
            gpkg_layers["reported"] = (shapely.points(x, y), {
                "name": np.array([p["name"] for p in places], dtype=object),
                "category": np.array([p["category"] for p in places], dtype=object),
                "osm_tag": np.array([p["tag"] for p in places], dtype=object),
                "osm_id": np.array([p["osm_id"] for p in places], dtype=object),
                "raise_m": np.round(r_m, 2), "max_depth_m": np.round(d_m, 2),
                "hand_m": np.round(h_m, 1), "storms_under_water": wet_r,
                "storms_mapped": seen_r,
                "floor_class": np.array([labels[c] if c >= 0 else "" for c in cls], dtype=object),
                **{f"under_water_{e}": state[e].astype(object) for e in ev_ids},
                "read_at": sampled}, "Point")
        ctx["_buildings_reported"] = {"places": places, "x": x, "y": y, "raise_m": r_m,
                                      "row": row, "col": col, "inside": inside,
                                      "wet": wet_r, "seen": seen_r,
                                      "cls": cls, "state": state}

    outs.append(write_csv(f"{base}_counts.csv", ["source", "measure", "item", "buildings"],
                          count_rows))
    from .buildings_areas import areas_config, by_area, write_rows
    if areas_config(cfg) and ctx.get("_buildings_estimate") is not None:
        rows, arec = by_area(cfg, grid, area, ctx["_buildings_estimate"],
                             ctx.get("_buildings_reported"))
        outs.append(write_rows(f"{base}_by_area.csv", rows, ev_ids))
        record["by_area"] = arec
        summary["by_area"] = rows
        top = [r for r in rows if not r["area"].startswith("Other")][:5]
        print("      by area (share of its buildings that need a higher floor): "
              + ", ".join(f"{r['area']} {r['label_pct']}" for r in top))
    if gpkg_layers:
        gp = Path(f"{base}.gpkg")
        if gp.exists():
            gp.unlink()
        outs.append(write_gpkg(gp, gpkg_layers, grid.crs))
    record.update({"freeboard_m": float(f["freeboard_m"]), "events": ev_ids,
                   "read": {"estimate": "centre (point on surface) of each footprint",
                            "reported": "worst cell of the footprint, or the point"},
                   "summary": summary})
    def dated(k):                        # the version used, in the credit itself
        c = b[k]["credit"].rstrip(".")
        return f"{c}; data as of {versions[k]['data_as_of'][:10]}." if k in versions else c + "."
    same = (b["estimate"] and b["reported"]
            and resolve(cfg, b["estimate"]["path"]) == resolve(cfg, b["reported"]["path"]))
    credits = " ".join(dated(k) for k in ("estimate", "reported") if b[k])
    if same:                             # one extract for both: one date, said once
        credits = (b["estimate"]["credit"].rstrip(".") + ". " + b["reported"]["credit"]
                   .rstrip(".") + f"; OpenStreetMap data as of "
                   f"{versions['reported']['data_as_of'][:10]}.")
    return outs, record, summary, credits
