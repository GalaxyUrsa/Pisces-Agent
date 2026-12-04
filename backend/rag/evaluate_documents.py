"""Frozen synthetic cruise log evaluation. No production documents are uploaded."""
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from matplotlib.figure import Figure
from matplotlib.backends.backend_pdf import PdfPages

from . import documents
from .evaluate import expected_hit
from .ocean_rag import search
from .evidence_index import DATABASE, ROOT

# Fields, values, questions and units are fixed independently of retrieval.
CASES = [
    ("salinity","34.7","practical salinity","盐度是多少"),
    ("temperature","17.2","potential temperature","位温是多少"),
    ("depth","82","maximum depth","最大深度是多少"),
    ("interval","360","sampling interval","采样间隔是多少"),
    ("longitude","116.2","east longitude","东经是多少"),
    ("latitude","21.4","north latitude","北纬是多少"),
]
UNANSWERABLE = ["维护人电话号码是多少","设备保修到哪一年"]


def fixtures():
    doc = Document()
    pdf = BytesIO()
    txt = []
    entries = {}
    csv = ["station,reading"]
    with PdfPages(pdf) as writer:
        for i in range(12):
            field,value,label,_ = CASES[i%6]
            if i >= 6:
                value = str(300+i)
            station = f"ST{i+1:02d}"
            sentence = f"{station} {label} = {value}"
            fig = Figure(figsize=(5,2))
            fig.text(.08,.55,sentence)
            writer.savefig(fig)
            doc.add_paragraph(sentence)
            txt.append(sentence)
            entries[station]={field:value}
            csv.append(f"{station},{value}")
    word = BytesIO()
    doc.save(word)
    return {"stations.pdf":pdf.getvalue(),"stations.docx":word.getvalue(),
            "stations.json":json.dumps(entries).encode(),"stations.csv":"\n".join(csv).encode(),
            "stations.txt":"\n\n".join(txt).encode()}


def run(db):
    jobs=[]
    versions=[]
    for name,data in fixtures().items():
        doc,version = documents.ingest(db,name,data)
        versions.append(version)
        suffix=Path(name).suffix
        for i,(field,value,_,q) in enumerate(CASES,1):
            station=f"ST{i:02d}"
            location={".pdf":f"第 {i} 页",".docx":f" 段落 {i}",".json":f"/{station}/{field}",
                      ".csv":f"记录 {i}",".txt":f"行 {2*i-1}–{2*i-1}"}[suffix]
            question = f"{station} 的 reading 是多少" if suffix==".csv" else f"{station} 的{q}"
            jobs.append((doc,question,location,value,suffix))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda v:documents.enrich(db,v),versions))
    with documents.connect(db) as con:
        ready = con.execute("SELECT count(*) FROM pieces WHERE vector IS NOT NULL").fetchone()[0]
    print("embedded pieces:",ready,flush=True)
    for label,semantic,rerank in [("lexical",False,False),("fusion",True,False),("reranked",True,True)]:
        def score(job):
            doc,q,location,value,fmt=job
            hits=documents.retrieve(db,q,doc,semantic=semantic,rerank=rerank)
            return fmt,any(r["document_id"]==doc and r["location"]==location and value in r["excerpt"] for r in hits)
        with ThreadPoolExecutor(4) as pool:
            rows=list(pool.map(score,jobs))
        print(label, {fmt:sum(v for f,v in rows if f==fmt) for fmt in sorted(set(f for f,_ in rows))},flush=True)
    # Related evidence is allowed for missing questions; never count a related passage as a gold answer.
    for doc in documents.listing(db):
        for q in UNANSWERABLE:
            hits=documents.retrieve(db,q,doc["id"],semantic=False,rerank=False)
            print("unanswerable",doc["name"],q,[r["location"] for r in hits])
    questions = sum((json.loads((ROOT/name).read_text()) for name in ("questions.json","holdout.json")),[])
    scored=[]
    for q in questions:
        expected=q.get("requires",[q] if "doc" in q else [])
        if expected:
            hits=search(DATABASE,q["question"],q.get("product"))["evidence"]
            scored.append(all(any(expected_hit(e,r) for r in (hits[:1] if q.get("first") else hits)) for e in expected))
    print("builtins",sum(scored),"/",len(scored))


if __name__=="__main__":
    with TemporaryDirectory() as folder:
        run(Path(folder)/"documents.sqlite3")
