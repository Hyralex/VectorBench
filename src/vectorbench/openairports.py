"""Independent airport index and on-demand OSM geometry."""
import csv
from contextlib import contextmanager
import xml.etree.ElementTree as ET
import json
import math
import os
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .taxidata import Layout, _fallback
from .taxi import project

DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VectorBench"
INDEX = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "data" / "airports.sqlite"
ENDPOINTS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
UA = "VectorBench/0.8.0 (+https://github.com/Hyralex/VectorBench)"


@contextmanager
def connection(path):
    db = sqlite3.connect(path)
    try:
        with db:
            yield db
    finally:
        db.close()


def compile_index(folder):
    folder = Path(folder)
    with connection(folder / "airports.sqlite") as db:
        for table, file in (("airports", "airports"), ("runways", "runways"), ("frequencies", "airport-frequencies")):
            with (folder / (file + ".csv")).open(encoding="utf-8", newline="") as stream:
                rows = csv.DictReader(stream)
                cols = rows.fieldnames
                db.execute(f"DROP TABLE IF EXISTS {table}")
                db.execute(f"CREATE TABLE {table} ({','.join(cols)})")
                db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' for _ in cols)})",
                               ([row[c] for c in cols] for row in rows))
        db.execute("CREATE INDEX ident ON airports(ident)")
        db.execute("CREATE INDEX runway_airport ON runways(airport_ident)")
        db.execute("CREATE INDEX frequency_airport ON frequencies(airport_ident)")


class AirportDB:
    def __init__(self, index=INDEX, cache=None):
        self.index = Path(index)
        self.cache = Path(cache or DATA / "airport-layouts.sqlite")
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        seed = self.index.parent / "starter.sqlite"
        if not self.cache.exists() and seed.exists():
            import shutil
            shutil.copyfile(seed,self.cache)
        with connection(self.cache) as db:
            db.execute("CREATE TABLE IF NOT EXISTS layouts (icao TEXT PRIMARY KEY, payload TEXT)")
            if seed.exists() and seed.resolve() != self.cache.resolve():
                with connection(seed) as starter:
                    db.executemany("INSERT OR IGNORE INTO layouts VALUES (?,?)",
                                   starter.execute("SELECT icao,payload FROM layouts"))
        self.airports = {}
        if self.index.exists():
            with connection(self.index) as db:
                for ident, name, lat, lon, elev, country, kind in db.execute(
                    "SELECT ident,name,latitude_deg,longitude_deg,elevation_ft,iso_country,type FROM airports WHERE type IN ('small_airport','medium_airport','large_airport')"):
                    if len(ident) <= 5 and ident.isalnum():
                        self.airports[ident] = (name, float(lat), float(lon), float(elev or 0), country, kind)

    def cached(self):
        result = {}
        with connection(self.cache) as db:
            for code, payload in db.execute("SELECT icao,payload FROM layouts"):
                row = json.loads(payload)
                if code in self.airports:
                    result[code] = self.convert(code, row)
        return result

    def nearest(self, lat, lon):
        def distance(item):
            _, a, b, *_ = item[1]
            return math.hypot(a-lat, ((b-lon+180)%360-180)*math.cos(math.radians(lat)))
        return min(self.airports.items(), key=distance)[0]

    def details(self, code):
        with connection(self.index) as db:
            db.row_factory = sqlite3.Row
            runways = [dict(r) for r in db.execute("SELECT * FROM runways WHERE airport_ident=? AND closed!='1'", (code,))]
            freqs = [dict(r) for r in db.execute("SELECT * FROM frequencies WHERE airport_ident=?", (code,))]
        return runways, freqs

    def download(self, code):
        with connection(self.cache) as db:
            row = db.execute("SELECT payload FROM layouts WHERE icao=?", (code,)).fetchone()
        if row:
            return self.convert(code, json.loads(row[0]))
        _, lat, lon, *_ = self.airports[code]
        query = f'[out:json][timeout:25];(nwr["aeroway"~"^(taxiway|taxilane|runway|parking_position|holding_position)$"](around:5000,{lat},{lon}););out geom;'
        for endpoint in ENDPOINTS:
            try:
                req = Request(endpoint+"?"+urlencode({"data":query}), headers={"User-Agent":UA})
                with urlopen(req, timeout=35) as response:
                    payload = json.load(response)
                return self.store(code, payload)
            except (OSError, ValueError) as error:
                last = error
        try:
            # The public map API is a fallback for small airport-only extracts.
            bbox = f"{lon-.025},{lat-.012},{lon+.025},{lat+.012}"
            req = Request("https://api.openstreetmap.org/api/0.6/map?"+urlencode({"bbox":bbox}),
                          headers={"User-Agent":UA})
            with urlopen(req,timeout=35) as response:
                payload = osm_xml(response)
            return self.store(code,payload)
        except (OSError,ValueError) as error:
            raise ValueError(f"Airport download failed: {error}") from last

    def store(self, code, payload):
        layout = self.convert(code, payload)
        if not layout.edges:
            raise ValueError("No mapped taxiways at this airport")
        with connection(self.cache) as db:
            db.execute("INSERT OR REPLACE INTO layouts VALUES (?,?)", (code,json.dumps(payload)))
        return layout

    def convert(self, code, payload):
        name, lat, lon, elev, country, _ = self.airports[code]
        runways, freqs = self.details(code)
        types = {"ATIS":1,"CTAF":4,"GND":5,"TWR":6,"CLD":7,"APP":8,"DEP":9,"AWOS":12,"ASOS":13}
        names = {1:"ATIS",4:"CTAF",5:"Ground",6:"Tower",7:"Clearance",8:"Approach",9:"Departure",12:"AWOS",13:"ASOS"}
        frequencies = tuple((types[r["type"]],float(r["frequency_mhz"]),names[types[r["type"]]]) for r in freqs
                            if r["type"] in types and 118 <= float(r["frequency_mhz"]) <= 136.975)
        layout = Layout(code,name,lat,lon,elev,0.,frequencies,country)
        layout.open_data = True
        def xy(p):
            return layout.xy(p["lat"],p["lon"])
        for r in runways:
            if all(r[k] for k in ("le_latitude_deg","le_longitude_deg","he_latitude_deg","he_longitude_deg")):
                a = layout.xy(float(r["le_latitude_deg"]),float(r["le_longitude_deg"]))
                b = layout.xy(float(r["he_latitude_deg"]),float(r["he_longitude_deg"]))
                if a != b:
                    layout.runways.append((a,b,float(r["width_ft"] or 100)*.3048,r["le_ident"],r["he_ident"]))
        for element in payload.get("elements",[]):
            tag = element.get("tags",{})
            kind = tag.get("aeroway")
            points = [xy(p) for p in element.get("geometry",[]) if "lat" in p]
            if "lat" in element:
                points = [xy(element)]
            if kind in ("taxiway","taxilane") and len(points)>1 and points[0]!=points[-1]:
                try:
                    width = float(tag.get("width",15))
                except ValueError:
                    width = 15
                for a,b in zip(points,points[1:]):
                    if a != b:
                        layout.edges.append((a,b,width if width>0 else 15,False,tag.get("ref","")))
            elif kind == "holding_position" and points:
                layout.stops.append(points[0])
            elif kind == "parking_position" and points:
                layout.stands.append((*points[0],tag.get("ref","Parking")))
            elif kind == "runway" and not runways and len(points)>1 and points[0]!=points[-1]:
                labels = tag.get("ref","").split("/")
                layout.runways.append((points[0],points[-1],30.,labels[0],labels[-1]))
        # Snap stand links to an existing taxiway endpoint so the game and ATC share a connected graph.
        for x,y,label in layout.stands:
            if layout.edges:
                point = (x,y)
                near = min((p for edge in layout.edges if not edge[3] for p in edge[:2]),key=lambda p:math.dist(p,point))
                if 1 < math.dist(near,point) < 55:
                    layout.edges.append((near,point,12.,True,label))
        return layout

def osm_xml(stream):
    root = ET.parse(stream).getroot()
    nodes = {n.attrib["id"]:{"lat":float(n.attrib["lat"]),"lon":float(n.attrib["lon"])}
             for n in root.findall("node")}
    elements=[]
    for element in root:
        tags = {t.attrib["k"]:t.attrib["v"] for t in element.findall("tag")}
        if tags.get("aeroway") not in ("taxiway","taxilane","runway","parking_position","holding_position"):
            continue
        item={"tags":tags}
        if element.tag == "node":
            item.update(nodes[element.attrib["id"]])
        elif element.tag == "way":
            item["geometry"] = [nodes[n.attrib["ref"]] for n in element.findall("nd") if n.attrib["ref"] in nodes]
        else:
            continue
        elements.append(item)
    return {"elements":elements}
