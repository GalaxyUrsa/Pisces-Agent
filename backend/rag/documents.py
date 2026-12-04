"""Shared uploaded library. Built-in corpus refreshes cannot replace this index."""
import hashlib
import json
import os
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import numpy as np

from backend.react_agent.capabilities import dashscope_api_key
from .document_parser import parse

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, active TEXT);
CREATE TABLE IF NOT EXISTS revisions(id TEXT PRIMARY KEY, doc TEXT, name TEXT, digest TEXT, content BLOB, meta TEXT, status TEXT);
CREATE INDEX IF NOT EXISTS revision_digest ON revisions(digest);
CREATE TABLE IF NOT EXISTS pieces(id TEXT PRIMARY KEY, rev TEXT, data TEXT, semantic TEXT, vector BLOB);
CREATE INDEX IF NOT EXISTS by_revision ON pieces(rev);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(id UNINDEXED, tokens);
"""


@contextmanager
def connect(db):
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='words'").fetchone():
            con.executescript(SCHEMA)
        with con:
            yield con
    finally:
        con.close()


def tokens(text):
    out = []
    for part in re.findall(r"[a-zA-Z0-9_]+|[\u3400-\u9fff]+", text.lower()):
        if part.isascii() or len(part)==1:
            out.append(part)
        else:
            out.extend(part[i:i+2] for i in range(len(part)-1))
    return out


def listing(db, doc=None):
    if not db.exists():
        return []
    with connect(db) as con:
        rows = con.execute("""SELECT d.id,r.id AS version,r.name,r.status,r.meta FROM docs d
            JOIN revisions r ON r.id=d.active WHERE (? IS NULL OR d.id=?) ORDER BY r.rowid DESC""",(doc,doc))
        return [{**dict(r),"meta":json.loads(r["meta"])} for r in rows]


def ingest(db, name, data, doc=None, encoding=None, header=1, product=""):
    digest = hashlib.sha256(data).hexdigest()
    rows, meta = parse(name,data,encoding,header)
    if product.strip():
        meta["product"] = product.strip()
    with connect(db) as con:
        con.execute("BEGIN IMMEDIATE")
        if doc and not con.execute("SELECT 1 FROM docs WHERE id=?", (doc,)).fetchone():
            raise ValueError("目标文档不存在")
        existing = con.execute("""SELECT r.doc,r.id FROM revisions r JOIN docs d ON d.active=r.id
            WHERE digest=? AND (? IS NULL OR r.doc=?) AND meta=? LIMIT 1""",
            (digest,doc,doc,json.dumps(meta,ensure_ascii=False))).fetchone()
        if existing:
            return existing["doc"], existing["id"]
        doc = doc or uuid4().hex
        rev = uuid4().hex
        con.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)",
                    (rev,doc,name,digest,data,json.dumps(meta,ensure_ascii=False),"全文可查"))
        for i,row in enumerate(rows):
            ident = hashlib.sha256(f"{rev}/{i}".encode()).hexdigest()[:32]
            semantic = row.pop("semantic")
            if semantic:
                semantic = f"{name} {row['location']} {semantic}"[:2400]
            con.execute("INSERT INTO pieces VALUES(?,?,?,?,NULL)",(ident,rev,json.dumps(row,ensure_ascii=False),semantic))
            words = tokens(" ".join([name,row["location"],row["excerpt"],row.get("context","")]))
            con.execute("INSERT INTO words VALUES(?,?)",(ident," ".join(words)))
        con.execute("INSERT INTO docs VALUES(?,?) ON CONFLICT(id) DO UPDATE SET active=excluded.active",(doc,rev))
    return doc,rev


def cloud(path, body):
    base = os.environ.get("PISCES_RAG_CLOUD_BASE","https://dashscope.aliyuncs.com").rstrip("/")
    if not dashscope_api_key():
        raise ValueError("未配置语义模型")
    response = httpx.post(base+path,json=body,headers={"Authorization":"Bearer "+dashscope_api_key()},timeout=12)
    response.raise_for_status()
    return response.json()


def vectors(texts):
    data = cloud("/compatible-mode/v1/embeddings",dict(model="text-embedding-v4",input=texts,dimensions=512))
    arr = np.array([i["embedding"] for i in sorted(data["data"],key=lambda x:x["index"])],dtype="float32")
    if arr.shape != (len(texts),512) or not np.isfinite(arr).all():
        raise ValueError("向量响应无效")
    return arr / np.maximum(np.linalg.norm(arr,axis=1,keepdims=True),1e-12)


CLOUD_ERRORS = (ValueError,KeyError,IndexError,TypeError,httpx.HTTPError)


def enrich(db,rev):
    status = "语义检索就绪"
    try:
        while True:
            with connect(db) as con:
                rows = con.execute("SELECT id,semantic FROM pieces WHERE rev=? AND semantic!='' AND vector IS NULL LIMIT 10",(rev,)).fetchall()
            if not rows:
                break
            arr = vectors([r["semantic"] for r in rows])
            with connect(db) as con:
                con.executemany("UPDATE pieces SET vector=? WHERE id=?",[(v.tobytes(),r["id"]) for v,r in zip(arr,rows)])
    except CLOUD_ERRORS:
        status = "全文可查 · 语义索引待重试"
    with connect(db) as con:
        con.execute("UPDATE revisions SET status=? WHERE id=?",(status,rev))


def original(db,ident):
    if db.exists():
        with connect(db) as con:
            row = con.execute("""SELECT r.name,r.content,p.data FROM pieces p JOIN revisions r ON p.rev=r.id
                              WHERE p.id=?""",(ident,)).fetchone()
            if row:
                return row["name"],row["content"],json.loads(row["data"])


def retrieve(db,question,document_id=None,*,semantic=True,rerank=True,product=None):
    if not db.exists():
        return []
    terms = list(dict.fromkeys(tokens(question)))[:80]
    joins = " FROM pieces p JOIN revisions r ON r.id=p.rev JOIN docs d ON d.id=r.doc "
    scope = "((d.active=r.id AND (? IS NULL OR d.id=?)) OR r.id=?)"
    args = (document_id,)*3
    if product:
        scope += " AND (lower(json_extract(r.meta,'$.product'))=lower(?) OR instr(lower(r.name),lower(?))>0)"
        args += (product,product)
    scores = Counter()
    with connect(db) as con:
        lex = [] if not terms else con.execute("SELECT p.id"+joins+"JOIN words w ON p.id=w.id WHERE "+scope+
            " AND words MATCH ? ORDER BY bm25(words) LIMIT 20",(*args," OR ".join(f'"{t}"' for t in terms))).fetchall()
        for rank,row in enumerate(lex):
            scores[row["id"]] += 1/(60+rank)
        exact = re.search(r'第\s*(\d+)\s*(?:条|行)|记录\s*(\d+)',question)
        pointer = re.search(r'/[^\s，。？?]+',question)
        location = ("记录 "+(exact[1] or exact[2])) if exact else pointer[0] if pointer else None
        pinned = set()
        if location:
            pinned = {r[0] for r in con.execute("SELECT p.id"+joins+" WHERE "+scope+
                " AND json_extract(p.data,'$.location')=? LIMIT 20",(*args,location))}
            scores.update({ref:1 for ref in pinned})
        vecs = con.execute("SELECT p.id,p.vector"+joins+" WHERE "+scope+" AND vector IS NOT NULL",args).fetchall() if semantic else []
        if vecs:
            try:
                query = vectors([question])[0]
                matrix = np.stack([np.frombuffer(row["vector"],dtype="float32") for row in vecs])
                sims = matrix @ query
                for rank,i in enumerate(np.argsort(-sims)[:20]):
                    if sims[i] >= .35:
                        scores[vecs[i]["id"]] += 1/(60+rank)
            except CLOUD_ERRORS:
                pass
        results = []
        for ref,_ in scores.most_common(20):
            r = con.execute("SELECT p.data,r.id AS rev,r.doc,r.name"+joins+" WHERE p.id=?",(ref,)).fetchone()
            data = json.loads(r["data"])
            columns = [i for i,label in enumerate(data.get("labels",[]),1) if label and label.casefold() in question.casefold()]
            column = columns[0] if len(columns)==1 else None
            results.append(dict(column=column,chunk_id=ref,document_id=r["doc"],document_version=r["rev"],filename=r["name"],
                title=r["name"]+" · "+data["location"],url=f"/v1/knowledge/evidence/{ref}/preview",
                kind="uploaded",location=data["location"],anchors=data.get("anchors",[]),
                excerpt=(data["excerpt"]+" "+data.get("context","")).strip()[:2500],match_reasons=["文档检索"]))
    if rerank and vecs and len(results)>1:
        try:
            response = cloud("/api/v1/services/rerank/text-rerank/text-rerank",{
                "model":"qwen3-vl-rerank","input":{"query":{"text":question},"documents":[
                    {"text":r["title"]+" "+r["excerpt"]} for r in results]},"parameters":{"top_n":len(results)}})
            order = [v["index"] for v in response["output"]["results"]]
            if sorted(order)==list(range(len(results))):
                results = [results[i] for i in order]
                for row in results:
                    row["match_reasons"].append("云端重排")
        except CLOUD_ERRORS:
            pass
    return sorted(results,key=lambda r:r["chunk_id"] not in pinned)[:5]


def standard_records(db, name, pinned=None):
    """Return structured rows from one exact document revision, with original anchors."""
    if not db.is_file():
        return []
    with connect(db) as con:
        if pinned:
            revisions = con.execute("SELECT id,doc,name FROM revisions WHERE id=?", (pinned,)).fetchall()
        else:
            revisions = con.execute(
                "SELECT r.id,r.doc,r.name FROM revisions r JOIN docs d ON r.id=d.active"
            ).fetchall()
        selected = [row for row in revisions if name.casefold() in {row["name"].casefold(),
                    Path(row["name"]).stem.casefold()}]
        if len(selected) != 1:
            return []
        revision = selected[0]
        pieces = con.execute("SELECT id,data FROM pieces WHERE rev=? AND ("
                             "json_type(data, '$.labels')='array' OR json_type(data, '$.context')='text')",
                             (revision["id"],))
        records = []
        for piece in pieces:
            data = json.loads(piece["data"])
            if "labels" in data:
                labels = [label.strip().casefold() for label in data["labels"]]
                if len(set(labels)) != len(labels):
                    continue
                fields = dict(zip(labels, data["cells"]))
            else:
                try:
                    fields = json.loads(data["context"])
                except ValueError:
                    continue
                # Visit one leaf of each JSON object, with the value's exact pointer as its anchor.
                if not data["location"].endswith("/value"):
                    continue
            if not isinstance(fields, dict) or not {"field", "value"} <= fields.keys():
                continue
            chunk = piece["id"]
            preview = f"/v1/knowledge/evidence/{chunk}/preview"
            records.append((fields, {
                "kind": "uploaded", "chunk_id": chunk, "document_id": revision["doc"],
                "document_version": revision["id"], "title": revision["name"], "location": data["location"],
                "url": preview, "preview_url": preview, "original_url": f"/v1/knowledge/evidence/{chunk}/original",
                "anchors": data.get("anchors", []), "excerpt": data["excerpt"],
                "match_reasons": ["文档版本与结构化字段精确匹配"],
            }))
    return records
