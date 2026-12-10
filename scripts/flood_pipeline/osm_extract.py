"""What version of OpenStreetMap an .osm.pbf extract holds, read from the file itself.

Geofabrik writes the date of the data into the file header (osmosis_replication_timestamp),
so the same file name (honduras-latest.osm.pbf) can be replaced by a newer download and every
run still records, and credits, the version it actually used. No extra package: the header is
a small protobuf message, decoded here.
"""

import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path


def _varint(buf, i):
    out, shift = 0, 0
    while True:
        b = buf[i]
        i += 1
        out |= (b & 0x7F) << shift
        if not b & 0x80:
            return out, i
        shift += 7


def _fields(buf):
    """(field number, value) of a protobuf message; bytes for length-delimited fields."""
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(buf, i)
        elif wire == 2:
            n, i = _varint(buf, i)
            v, i = buf[i:i + n], i + n
        elif wire == 1:
            v, i = buf[i:i + 8], i + 8
        elif wire == 5:
            v, i = buf[i:i + 4], i + 4
        else:
            raise ValueError("not a protobuf message")
        yield num, v


def pbf_header(path):
    """{'data_as_of': 'YYYY-MM-DDTHH:MM:SSZ' or None, 'source', 'writing_program',
    'replication_url', 'sequence'} from the first block of an .osm.pbf."""
    with open(path, "rb") as f:
        n = struct.unpack(">I", f.read(4))[0]
        bh = dict(_fields(f.read(n)))
        if bh.get(1) != b"OSMHeader":
            raise ValueError(f"{Path(path).name}: not an OSM PBF file (no OSMHeader)")
        blob = dict(_fields(f.read(int(bh[3]))))
    if 3 in blob:
        data = zlib.decompress(blob[3])
    elif 1 in blob:
        data = blob[1]
    else:
        raise ValueError(f"{Path(path).name}: header block compressed in a way not read here")
    h = {}
    for num, v in _fields(data):
        h.setdefault(num, v)
    ts = h.get(32)
    return {"data_as_of": (datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                           if ts else None),
            "sequence": h.get(33),
            "replication_url": h[34].decode("utf-8", "replace") if 34 in h else None,
            "writing_program": h[16].decode("utf-8", "replace") if 16 in h else None,
            "source": h[17].decode("utf-8", "replace") if 17 in h else None}


def version_of(path):
    """{'data_as_of', 'date_from'} for any building/places file: the date inside an .osm.pbf
    header, otherwise the file's own modified date (said so)."""
    p = Path(path)
    if p.name.lower().endswith(".pbf"):
        try:
            h = pbf_header(p)
            if h["data_as_of"]:
                return {**h, "date_from": "pbf header (osmosis_replication_timestamp)"}
        except (ValueError, OSError, struct.error, zlib.error, IndexError) as e:
            print(f"      {p.name}: could not read the header date ({e}); using the file date")
    d = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"data_as_of": d, "date_from": "file modified date"}
