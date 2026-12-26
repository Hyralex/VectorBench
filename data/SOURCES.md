# Airport data

The airport index is generated from the OurAirports public-domain CSV dataset, retrieved 2026-12-25. https://ourairports.com/data/

The starter layouts for Auckland and Kaitaia contain OpenStreetMap data © OpenStreetMap contributors, downloaded 2026-12-25. This database is made available under the Open Database License (ODbL) 1.0. The original geographical data and the derived airport layouts are provided for reuse under that license. See https://www.openstreetmap.org/copyright and https://opendatacommons.org/licenses/odbl/1-0/.

The starter SQLite database includes the source geometry as JSON. The airport index SQLite database contains airport metadata, frequencies and runway records. VectorBench's `openairports.py` generates the taxi geometry from these sources.
