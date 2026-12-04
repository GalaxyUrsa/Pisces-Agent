"""Extract citable locations from uploaded documents, keeping retrieval text separate."""
import codecs
import csv
import json
import re
from itertools import islice
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

import pdfplumber
from docx import Document
from docx.table import Table

FORMATS = {".pdf", ".docx", ".json", ".csv", ".txt"}


def decode(data, encoding):
    choices = [encoding] if encoding else (["utf-16"] if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
                                           else ["utf-8-sig", "gb18030"])
    for candidate in choices:
        if candidate not in {"utf-8-sig", "utf-16", "gb18030"}:
            raise ValueError("请选择支持的文本编码")
        try:
            text = data.decode(candidate)
            if "\0" not in text:
                return text, candidate
        except UnicodeError:
            continue
    raise ValueError("文本解码失败，请指定编码")


def parse(name, data, encoding=None, header=1):
    suffix = Path(name).suffix.lower()
    rows, gaps = [], []
    meta = {"format": suffix, "gaps": gaps}

    def add(location, excerpt, semantic=None, **extra):
        if excerpt.strip():
            rows.append(dict(location=location, excerpt=excerpt, semantic=excerpt if semantic is None else semantic, **extra))
        if len(rows) > 100000:
            raise ValueError("文档超过十万条可索引记录，请分卷导入")

    def table_row(location, labels, cells, **extra):
        pairs = [f"{labels[i] if i < len(labels) and labels[i] else '列'+str(i+1)}={v}" for i, v in enumerate(cells)]
        semantic = " ".join(v for v in cells if re.search(r'[a-zA-Z\u3400-\u9fff]', v))
        add(location, " | ".join(pairs), semantic, labels=labels, cells=cells, **extra)

    if suffix in {".txt", ".json", ".csv"}:
        text, meta["encoding"] = decode(data, encoding)
        if suffix == ".csv":
            try:
                delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
            except csv.Error:
                delimiter = ","
            reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
            labels = []
            for i, cells in enumerate(reader, 1):
                if i == header:
                    labels = cells
                elif i > header and cells:
                    table_row(f"记录 {i-header}", labels, cells)
            meta.update(header=header, delimiter=delimiter)
        elif suffix == ".json":
            def walk(value, path, parent=None):
                if isinstance(value, dict) and value:
                    for key, child in value.items():
                        walk(child, path + "/" + key.replace("~", "~0").replace("/", "~1"), value)
                elif isinstance(value, list) and value:
                    if all(type(v) in (int, float) for v in value):
                        for i in range(0, len(value), 64):
                            add(f"{path}/{i}…{i+len(value[i:i+64])-1}", json.dumps(value[i:i+64]), "")
                    else:
                        for i, child in enumerate(value):
                            walk(child, f"{path}/{i}")
                else:
                    context = {k:v for k,v in islice((parent or {}).items(), 16) if not isinstance(v,(dict,list))}
                    raw = json.dumps(value, ensure_ascii=False)
                    add(path, raw, path + " " + (value if isinstance(value,str) else ""), context=json.dumps(context, ensure_ascii=False)[:1500])
            walk(json.loads(text), "")
        else:
            lines = text.splitlines()
            start = 0
            length = 0
            for i, line in enumerate([*lines, "" ]):
                if not line.strip() or length + len(line) > 900:
                    if i > start:
                        add(f"行 {start+1}–{i}", "\n".join(lines[start:i]))
                    start, length = (i if line.strip() else i+1), 0
                length += len(line)
            meta["lines"] = len(lines)
    elif suffix == ".docx":
        with ZipFile(BytesIO(data)) as archive:
            if sum(f.file_size for f in archive.infolist()) > 100_000_000:
                raise ValueError("Word 解压体积过大")
        section = ""
        for i, item in enumerate(Document(BytesIO(data)).iter_inner_content(), 1):
            if isinstance(item, Table):
                values = [[c.text for c in row.cells] for row in item.rows]
                for j, cells in enumerate(values[1:], 2):
                    table_row(f"{section} 表 {i} 行 {j}", values[0], cells)
                if len(values) == 1:
                    add(f"{section} 表 {i}", " | ".join(values[0]))
            else:
                if item.style and item.style.name.startswith("Heading"):
                    section = item.text
                add(f"{section} 段落 {i}", item.text)
    elif suffix == ".pdf":
        with pdfplumber.open(BytesIO(data)) as doc:
            meta["pages"] = len(doc.pages)
            previous_labels = []
            for page in doc.pages:
                def anchor(box):
                    return [{"page": page.page_number, "box": list(box)}]
                tables = page.find_tables()
                for t, table in enumerate(tables, 1):
                    values = [[v or "" for v in row] for row in table.extract()]
                    continuation = (table.bbox[1] < page.height * .15 and len(previous_labels) == len(values[0])
                                    and values[0] != previous_labels and any(re.search(r'\d', v) for v in values[0]))
                    labels = previous_labels if continuation else values[0]
                    for j, cells in enumerate(values):
                        table_row(f"第 {page.page_number} 页 表 {t} 行 {j+1}", labels, cells, anchors=anchor(table.rows[j].bbox))
                    previous_labels = labels
                words = [w for w in page.extract_words() if not any(
                    b.bbox[0] <= (w["x0"]+w["x1"])/2 <= b.bbox[2] and b.bbox[1] <= w["top"] <= b.bbox[3] for b in tables)]
                mid = page.width / 2
                left = [w for w in words if w["x1"] < mid-3]
                right = [w for w in words if w["x0"] > mid+3]
                columns = [left,right] if len(left)>8 and len(right)>8 and len(left)+len(right)==len(words) else [words]
                for column in columns:
                    for j in range(0,len(column),75):
                        part = column[j:j+75]
                        box = [min(w["x0"] for w in part),min(w["top"] for w in part),
                               max(w["x1"] for w in part),max(w["bottom"] for w in part)]
                        add(f"第 {page.page_number} 页", " ".join(w["text"] for w in part), anchors=anchor(box))
                if not words and not tables:
                    gaps.append(f"第 {page.page_number} 页无可提取文本")
                elif page.images:
                    gaps.append(f"第 {page.page_number} 页含未解析图像")
    else:
        raise ValueError("仅支持 PDF、DOCX、JSON、CSV、TXT")
    if not rows:
        raise ValueError("没有可检索内容：" + "，".join(gaps[:5]))
    meta["records"] = len(rows)
    return rows, meta
