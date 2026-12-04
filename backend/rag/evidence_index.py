"""Versioned originals and source coordinates for the local RAG."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import re
import sqlite3
import tempfile
from urllib.request import urlopen
import xml.etree.ElementTree as ET

import pdfplumber

from backend.paths import RAG_DATA_DIR

ROOT = Path(__file__).resolve().parent
LOCAL = RAG_DATA_DIR
DATABASE = LOCAL / "knowledge.sqlite3"
CF_NAMES = {
    "sea_water_salinity", "sea_water_practical_salinity", "sea_water_absolute_salinity",
    "sea_water_potential_temperature", "sea_water_temperature",
}
ROW = re.compile(r"([A-Za-z][A-Za-z0-9_]*)\s*\[([^\]\n]+)\]")
CAPTION = "Table 2: List of variables in datasets and their names and units in the NetCDF output"


def area(page, box):
    return {"page": page.page_number, "box": [round(value, 3) for value in box]}


def record(kind, excerpt, anchors=None, symbol="", section="", fields=None):
    return {"kind": kind, "excerpt": excerpt, "anchors": anchors or [],
            "symbol": symbol, "section": section, "fields": fields or {}}


def variable_table(pdf):
    rows, warnings = [], []
    for page in pdf.pages[9:11]:
        tables = page.find_tables()
        if len(tables) != 1:
            raise ValueError(f"PUM 第 {page.page_number} 页的变量表结构需要复核")
        table = tables[0]
        for geometry, cells in zip(table.rows, table.extract()):
            cropped = page.crop(geometry.bbox).extract_text().strip()
            lines = cropped.splitlines()
            if page.page_number == 11 and cropped == "sea_ice_thickness":
                if not rows or rows[-1]["symbol"] != "sithick":
                    raise ValueError("PUM sithick 续行需要复核")
                rows[-1]["excerpt"] += "\n" + cropped
                rows[-1]["anchors"].append(area(page, geometry.bbox))
                rows[-1]["fields"]["standard_name"] = cropped
                continue
            match = ROW.fullmatch(lines[0]) if lines else None
            if not match:
                if rows and not cropped.startswith("cmems_"):
                    warnings.append({"page": page.page_number, "text": cropped})
                continue
            if len(lines) not in (2, 3) or any(cells[1:]) or (
                len(lines) == 3 and not re.fullmatch(r"[a-z][a-z0-9_]+", lines[2])
            ):
                warnings.append({"page": page.page_number, "text": cropped})
                continue
            fields = {"units": match[2], "description": lines[1]}
            if len(lines) == 3:
                fields["standard_name"] = lines[2]
            rows.append(record("variable", cropped, [area(page, geometry.bbox)], match[1],
                               "Table 2 · Details of datasets", fields))
    if not {"so", "thetao", "uo", "vo", "zos", "sithick"}.issubset(row["symbol"] for row in rows):
        raise ValueError("PUM 变量表的核心行需要复核")
    caption = next((line["text"] for line in pdf.pages[10].extract_text_lines()
                    if line["text"].startswith(CAPTION)), "")
    if not caption:
        raise ValueError("PUM Table 2 表题需要复核")
    for row in rows:
        row["fields"]["table_caption"] = caption
    return rows, warnings


def pdf_records(payload, source):
    with pdfplumber.open(BytesIO(payload)) as pdf:
        cover = pdf.pages[0].extract_text() or ""
        issue = re.search(r"\bIssue\s*:?\s*(\d+(?:\.\d+)+)", cover, re.I)
        if not issue:
            raise ValueError(f"{source} 无法识别文档版本")
        verified_table = source == "pum" and issue[1] == "1.7"
        records, warnings = variable_table(pdf) if verified_table else ([], [])
        section = ""
        paragraphs = []
        for page in pdf.pages:
            paragraph = []
            table_start = None
            if verified_table and page.page_number in (10, 11):
                table_start = page.find_tables()[0].bbox[1]
            for line in page.extract_text_lines():
                value = line["text"]
                if value.startswith("© EU Copernicus Marine Service") or (
                    value.startswith("Copernicus Marine Service PUM for")
                ) or (source == "quid" and page.page_number > 1 and (
                    value.startswith(("Quality Information Document Ref", "For products Date"))
                    or re.match(r"^GLOBAL_.* Issue ", value)
                )):
                    continue
                is_heading = bool(re.match(r"^(?:[IVX]+[.)\s]+|[a-h]\)\s)", value)) or value in {
                    "Temperature", "Salinity", "Summary of the results", "Ocean currents",
                }
                if paragraph and (is_heading or line["top"] - paragraph[-1]["bottom"] > 6):
                    paragraphs.append((section, paragraph))
                    paragraph = []
                if is_heading:
                    section = value
                if table_start is not None and line["top"] >= table_start:
                    if ROW.fullmatch(value) or page.page_number == 11 or any(
                        anchor["box"][1] <= line["top"] <= anchor["box"][3]
                        for row in records
                        for anchor in row["anchors"] if anchor["page"] == page.page_number
                    ):
                        continue
                paragraph.append({**line, "page": page.page_number})
            if paragraph:
                paragraphs.append((section, paragraph))
        merged = []
        for heading, lines in paragraphs:
            if merged:
                previous_heading, previous = merged[-1]
                if (source == "quid" and heading == previous_heading
                        and previous[-1]["page"] + 1 == lines[0]["page"]
                        and not previous[-1]["text"].endswith((".", "!", "?"))
                        and re.match(r"^[a-z0-9]", lines[0]["text"])):
                    previous.extend(lines)
                    continue
            merged.append((heading, lines))
        for heading, lines in merged:
            records.extend(paragraph_records(lines, heading))
        return issue[1], records, warnings


def paragraph_records(lines, section):
    if not lines:
        return
    # Keep sentences intact and preserve the coordinates of every contributing line.
    joined = " ".join(line["text"] for line in lines)
    spans = list(re.finditer(r".+?(?:[.!?](?=\s+[A-Z]|$)|$)", joined))
    offsets, position = [], 0
    for line in lines:
        offsets.append(position)
        position += len(line["text"]) + 1
    start = 0
    while start < len(spans):
        end = start + 1
        while end < len(spans) and spans[end - 1].end() - spans[start].start() < 900:
            end += 1
        left, right = spans[start].start(), spans[end - 1].end()
        selected = [line for line, offset in zip(lines, offsets)
                    if offset < right and offset + len(line["text"]) > left]
        page_lines = {}
        for line in selected:
            page_lines.setdefault(line["page"], []).append(line)
        anchors = []
        for page, group in page_lines.items():
            box = (min(line["x0"] for line in group), group[0]["top"],
                   max(line["x1"] for line in group), group[-1]["bottom"])
            anchors.append({"page": page, "box": [round(value, 3) for value in box]})
        yield record("paragraph", joined[left:right].strip(), anchors, section=section)
        start = end - 1 if end - start > 2 and end < len(spans) else end


def cf_records(payload):
    root = ET.fromstring(payload)
    version = root.findtext("version_number")
    entries = {entry.get("id"): entry for entry in root.findall("entry") if entry.get("id") in CF_NAMES}
    if not version or entries.keys() != CF_NAMES:
        raise ValueError("CF 表缺少版本或所需标准名")
    results = []
    for name, entry in entries.items():
        fields = {"units": entry.findtext("canonical_units"), "description": entry.findtext("description")}
        results.append(record("cf_entry", f"{name}\n{fields['units']}\n{fields['description']}",
                              symbol=name, section="CF Standard Name Table", fields=fields))
    return version, results, []


def store_original(digest, payload):
    archive = LOCAL / "originals"
    archive.mkdir(parents=True, exist_ok=True)
    path = archive / digest
    if path.exists() and sha256(path.read_bytes()).hexdigest() == digest:
        return
    with tempfile.NamedTemporaryFile(dir=archive, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(payload)
            temporary.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def ingest(database, refresh=False):
    LOCAL.mkdir(parents=True, exist_ok=True)
    sources, records = [], []
    active = {}
    if database.is_file() and not refresh:
        with closing(sqlite3.connect(database)) as connection:
            if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'active_sources'").fetchone():
                active = dict(connection.execute("SELECT id, digest FROM active_sources"))
    for source in json.loads((ROOT / "sources.json").read_text()):
        path = LOCAL / source["file"]
        if source["id"] in active:
            digest = active[source["id"]]
            payload = (LOCAL / "originals" / digest).read_bytes()
            if sha256(payload).hexdigest() != digest:
                raise ValueError("当前索引的原件校验失败，请刷新来源")
        elif refresh or not path.exists():
            with urlopen(source["url"], timeout=120) as response:
                payload = response.read(25_000_001)
        else:
            payload = path.read_bytes()
        if len(payload) > 25_000_000:
            raise ValueError("来源文件超过 25 MB")
        digest = sha256(payload).hexdigest()
        version, chunks, warnings = (cf_records(payload) if source["id"] == "cf"
                                     else pdf_records(payload, source["id"]))
        if not chunks:
            raise ValueError(f"{source['file']} 无可检索文本")
        store_original(digest, payload)
        sources.append({**source, "version": version, "sha256": digest, "review": warnings})
        for chunk in chunks:
            location = f"page={chunk['anchors'][0]['page']}" if chunk["anchors"] else chunk["symbol"]
            identity = [source["id"], digest, location, chunk["anchors"], chunk["excerpt"]]
            identifier = sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:32]
            url = source["url"] if source["id"] != "cf" else (
                f"https://cfconventions.org/Data/cf-standard-names/{version}/build/cf-standard-name-table.html"
            )
            records.append({**chunk, "chunk_id": identifier, "location": location, "url": url,
                            "document_id": source["id"], "document_version": version, "product": source["product"],
                            "sha256": digest, "filename": source["file"],
                            "original_url": f"/api/original/{identifier}",
                            "preview_url": f"/api/preview/{identifier}"})
    index_version = sha256(json.dumps(records, ensure_ascii=False).encode()).hexdigest()[:20]
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE TABLE IF NOT EXISTS source_files (id, digest, data, PRIMARY KEY(id, digest))")
        connection.execute("""CREATE TABLE IF NOT EXISTS chunks
            (id TEXT PRIMARY KEY, document, version, product, kind, symbol, data)""")
        connection.execute("CREATE INDEX IF NOT EXISTS exact_lookup ON chunks(symbol, kind, product, version)")
        connection.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(excerpt, section, id UNINDEXED)")
        connection.execute("CREATE TABLE IF NOT EXISTS current_index (version TEXT)")
        connection.executemany("INSERT OR IGNORE INTO source_files VALUES (?, ?, ?)",
                               [(s["id"], s["sha256"], json.dumps(s, ensure_ascii=False)) for s in sources])
        connection.executemany("INSERT OR REPLACE INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (r["chunk_id"], r["document_id"], r["document_version"], r["product"], r["kind"],
             r["symbol"].lower(), json.dumps(r, ensure_ascii=False)) for r in records
        ])
        connection.execute("DELETE FROM chunk_fts")
        connection.executemany("INSERT INTO chunk_fts VALUES (?, ?, ?)",
                               [(r["excerpt"], r["section"], r["chunk_id"]) for r in records])
        connection.execute("CREATE TABLE IF NOT EXISTS active_sources (id PRIMARY KEY, digest)")
        connection.execute("DELETE FROM active_sources")
        connection.executemany("INSERT INTO active_sources VALUES (?, ?)", [(s["id"], s["sha256"]) for s in sources])
        connection.execute("DELETE FROM current_index")
        connection.execute("INSERT INTO current_index VALUES (?)", (index_version,))
    return {"index_version": index_version, "chunks": len(records), "sources": sources}


def original_for(database, identifier):
    with closing(sqlite3.connect(database)) as connection:
        row = connection.execute("SELECT data FROM chunks WHERE id = ?", (identifier,)).fetchone()
    if row is None:
        raise FileNotFoundError(identifier)
    entry = json.loads(row[0])
    payload = (LOCAL / "originals" / entry["sha256"]).read_bytes()
    if sha256(payload).hexdigest() != entry["sha256"]:
        raise ValueError("原件校验失败")
    return entry, payload


def preview_original(evidence, payload, page_number=None):
    if evidence["kind"] == "cf_entry":
        if page_number is not None:
            raise FileNotFoundError(page_number)
        entry = ET.fromstring(payload).find(f"entry[@id='{evidence['symbol']}']")
        if entry is None:
            raise FileNotFoundError(evidence["symbol"])
        return {"xml": ET.tostring(entry, encoding="unicode").strip()}

    anchors = evidence["anchors"]
    page_number = anchors[0]["page"] if page_number is None else page_number
    boxes = [anchor["box"] for anchor in anchors if anchor["page"] == page_number]
    if not boxes:
        raise FileNotFoundError(page_number)
    with pdfplumber.open(BytesIO(payload)) as pdf:
        image = pdf.pages[page_number - 1].to_image(resolution=120)
        for box in boxes:
            image.draw_rect(box, fill=(50, 130, 225, 36), stroke=(20, 100, 210, 255), stroke_width=2)
        buffer = BytesIO()
        image.annotated.save(buffer, format="PNG")
    return buffer.getvalue()
