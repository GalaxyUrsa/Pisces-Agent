import re
import sqlite3

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from backend.react_agent.agent import SearchOceanKnowledge
from backend.react_agent.capabilities import ToolError
from backend.rag.evidence_index import DATABASE, original_for, preview_original
from backend.rag.ocean_rag import search

router = APIRouter(prefix="/v1/knowledge", tags=["knowledge"])
UNAVAILABLE = "海洋知识库当前不可用。"


def search_knowledge(question, product=None):
    try:
        result = search(DATABASE, question, product or None)
    except (sqlite3.Error, OSError, ValueError, KeyError, IndexError, TypeError) as error:
        raise ToolError(UNAVAILABLE, "KNOWLEDGE_UNAVAILABLE") from error

    evidence = [
        {**item, "title": f"{item['document_id'].upper()} {item['document_version']} · {item['location']}",
         "preview_url": f"/v1/knowledge/evidence/{item['chunk_id']}/preview",
         "original_url": f"/v1/knowledge/evidence/{item['chunk_id']}/original"}
        for item in result["evidence"]
    ]
    return {"index_version": result["index_version"], "evidence": evidence}


def knowledge_tool(question, product=None):
    result = search_knowledge(question, product)
    return {"index_version": result["index_version"], "sources": result["evidence"],
            "status": "matched" if result["evidence"] else "no_match"}


@router.post("/search")
def search_endpoint(request: SearchOceanKnowledge):
    try:
        return search_knowledge(request.question, request.product)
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
    evidence, payload = load_evidence(chunk_id)
    media_type = "application/xml" if evidence["kind"] == "cf_entry" else "application/pdf"
    return Response(payload, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{evidence["filename"]}"',
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/evidence/{chunk_id}/preview")
def preview_endpoint(chunk_id: str, page: int | None = None):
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
