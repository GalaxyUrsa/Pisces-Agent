import csv
import mimetypes
from pathlib import Path
from urllib.parse import quote
from zipfile import BadZipFile
import re
import sqlite3

from fastapi import APIRouter, HTTPException, BackgroundTasks, File, Form, UploadFile
from fastapi.responses import Response

from backend.react_agent.agent import SearchOceanKnowledge
from backend.react_agent.capabilities import ToolError
from backend.rag.evidence_index import DATABASE, original_for, preview_original
from backend.rag.ocean_rag import search, query_parts
from backend.rag import documents
from backend.rag.document_parser import FORMATS

router = APIRouter(prefix="/v1/knowledge", tags=["knowledge"])
UNAVAILABLE = "海洋知识库当前不可用。"


def library():
    return DATABASE.with_name("documents.sqlite3")


@router.get("/documents")
def list_documents():
    return documents.listing(library())


@router.get("/documents/{document_id}")
def document_status(document_id: str):
    matches = documents.listing(library(), document_id)
    if not matches:
        raise HTTPException(404, "文档不存在")
    return matches[0]


@router.post("/documents", status_code=201)
def add_document(background: BackgroundTasks, file: UploadFile = File(), document_id: str | None = Form(None),
                 encoding: str | None = Form(None), header: int = Form(1, ge=0), product: str = Form("", max_length=120)):
    name = Path(file.filename or "").name
    if Path(name).suffix.lower() not in FORMATS:
        raise HTTPException(422, "支持 PDF、DOCX、JSON、CSV、TXT")
    data = file.file.read(25_000_001)
    if len(data)>25_000_000:
        raise HTTPException(413, "单份文档上限为 25 MB")
    try:
        doc, rev = documents.ingest(library(), name, data, document_id, encoding, header, product)
    except (ValueError, csv.Error, RecursionError, BadZipFile, KeyError) as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        if type(error).__module__.startswith(("pdf", "docx", "lxml")):
            raise HTTPException(422, "原件无法解析，请检查是否损坏或加密") from error
        raise
    background.add_task(documents.enrich,library(),rev)
    return document_status(doc)


@router.post("/documents/{document_id}/retry")
def retry(document_id: str, background: BackgroundTasks):
    item = document_status(document_id)
    background.add_task(documents.enrich,library(),item["version"])
    return item


def search_knowledge(question, product=None, document_id=None):
    try:
        if document_id or (not DATABASE.exists() and library().exists()):
            result = {"evidence": [], "requests": [], "index_version": "documents"}
        else:
            result = search(DATABASE, question, product or None)
        if library().exists():
            groups = result["requests"] or [{"question":p,"exact":False,"evidence_ids":[]} for p in query_parts(question)]
            pool = {r["chunk_id"]:r for r in result["evidence"]}
            ranked = []
            for group in groups:
                found = documents.retrieve(library(), group["question"], document_id, product=product)
                pool.update({r["chunk_id"]:r for r in found})
                old, new = group["evidence_ids"], [r["chunk_id"] for r in found]
                if group["exact"]:
                    ids = old
                else:
                    ids = [v for i in range(max(len(old),len(new))) for seq in (new,old) for v in seq[i:i+1]]
                group["evidence_ids"] = ids
                ranked.append(ids)
            selected = list(dict.fromkeys(v for i in range(5) for group in ranked for v in group[i:i+1]))[:5]
            for group in groups:
                group["evidence_ids"] = [v for v in group["evidence_ids"] if v in selected]
            result.update(evidence=[pool[v] for v in selected], requests=groups)
    except (sqlite3.Error, OSError, ValueError, KeyError, IndexError, TypeError) as error:
        raise ToolError(UNAVAILABLE, "KNOWLEDGE_UNAVAILABLE") from error

    evidence = [
        {**item, "title": item.get("title") or f"{item['document_id'].upper()} {item['document_version']} · {item['location']}",
         "index_version": result["index_version"],
         "preview_url": f"/v1/knowledge/evidence/{item['chunk_id']}/preview",
         "original_url": f"/v1/knowledge/evidence/{item['chunk_id']}/original"}
        for item in result["evidence"]
    ]
    return {"index_version": result["index_version"], "evidence": evidence, "requests": result["requests"]}


def knowledge_tool(question, product=None, document_id=None):
    result = search_knowledge(question, product, document_id)
    return {"index_version": result["index_version"], "sources": result["evidence"],
            "requests": result["requests"],
            "status": "matched" if result["evidence"] else "no_match"}


@router.post("/search")
def search_endpoint(request: SearchOceanKnowledge):
    try:
        return search_knowledge(request.question, request.product, request.document_id)
    except ToolError as error:
        raise HTTPException(503, str(error)) from error


def load_evidence(chunk_id):
    if not re.fullmatch(r"[0-9a-f]{32}", chunk_id):
        raise HTTPException(404, "未找到知识库证据。")
    try:
        return original_for(DATABASE, chunk_id)
    except FileNotFoundError as error:
        raise HTTPException(404, "未找到知识库证据或原件。") from error
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError) as error:
        raise HTTPException(503, UNAVAILABLE) from error


@router.get("/evidence/{chunk_id}/original")
def original_endpoint(chunk_id: str):
    uploaded = documents.original(library(),chunk_id)
    if uploaded:
        name,data,_ = uploaded
        return Response(data,media_type=mimetypes.guess_type(name)[0] or "application/octet-stream",
                        headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(name,safe=""),
                                 "X-Content-Type-Options":"nosniff"})
    evidence, payload = load_evidence(chunk_id)
    media_type = "application/xml" if evidence["kind"] == "cf_entry" else "application/pdf"
    return Response(payload, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{evidence["filename"]}"',
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/evidence/{chunk_id}/preview")
def preview_endpoint(chunk_id: str, page: int | None = None, column: int | None = None):
    uploaded = documents.original(library(),chunk_id)
    if uploaded:
        _, payload, row = uploaded
        if not row.get("anchors"):
            fields = [("▶ " if i == column else "") + f"列 {i} · {label}: {v}" for i,(label,v) in enumerate(zip(row.get("labels",[]),row.get("cells",[])),1)]
            return Response("\n".join([row["location"],row["excerpt"],*fields,row.get("context","")]),media_type="text/plain")
        evidence = {**row,"kind":"uploaded"}
    else:
        evidence, payload = load_evidence(chunk_id)
    try:
        preview = preview_original(evidence, payload, page)
    except FileNotFoundError as error:
        raise HTTPException(404, "证据中没有该原文位置。") from error
    except (OSError, ValueError, IndexError) as error:
        raise HTTPException(503, "无法预览知识库原件。") from error
    if isinstance(preview, dict):
        return Response(preview["xml"], media_type="text/plain")
    return Response(preview, media_type="image/png")
