import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient
from matplotlib.figure import Figure

from backend.api.main import app
from backend.rag import documents
from backend.rag.document_parser import parse


class DocumentTests(unittest.TestCase):
    def test_formats_and_anchors(self):
        fig = Figure()
        fig.text(.1,.8,"left station"); fig.text(.7,.8,"right station")
        buf = BytesIO(); fig.savefig(buf,format="pdf")
        rows,meta = parse("survey.pdf",buf.getvalue())
        self.assertEqual(meta["pages"],1)
        self.assertEqual(rows[0]["anchors"][0]["page"],1)
        doc = Document(); doc.add_heading("站位",1); t=doc.add_table(2,2)
        t.cell(0,0).text="站名"; t.cell(0,1).text="盐度"; t.cell(1,0).text="A"; t.cell(1,1).text="32"
        buf = BytesIO(); doc.save(buf)
        self.assertEqual(parse("站位.docx",buf.getvalue())[0][-1]["excerpt"],"站名=A | 盐度=32")
        self.assertEqual(parse("a.json",b'{"a/b~":[{"units":"K"}]}')[0][0]["location"],"/a~1b~0/0/units")
        rows,_=parse("a.csv",'站,值,值\r\n"A\nB",2,3'.encode())
        self.assertEqual(rows[0]["cells"],["A\nB","2","3"])
        rows,meta=parse("a.txt","南海\n\n温度".encode("gb18030"))
        self.assertEqual((rows[-1]["location"],meta["encoding"]),("行 3–3","gb18030"))

    def test_version_publication_and_routes(self):
        with TemporaryDirectory() as d, patch("backend.api.knowledge.DATABASE",Path(d)/"builtins.sqlite3"), patch(
                "backend.api.main.STATE",Path(d)/"state"), patch("backend.rag.documents.vectors",side_effect=ValueError("offline")), TestClient(app) as client:
            base="/v1/knowledge"
            def save(payload, **fields):
                response=client.post(base+"/documents",files={"file":("数据.csv",payload)},data=fields)
                self.assertEqual(response.status_code,201,response.text)
                return response.json()
            payload="站位,盐度\nA,32\nB,33".encode()
            with ThreadPoolExecutor(2) as pool:
                a,b=pool.map(save,[payload,payload])
            self.assertEqual(a["version"],b["version"])
            def query(doc):
                return client.post(base+"/search",json={"question":"第 2 条记录的盐度","document_id":doc}).json()["evidence"][0]
            old=query(a["id"])
            self.assertEqual(old["column"],2)
            self.assertIn("▶ 列 2",client.get(old["preview_url"],params={"column":2}).text)
            self.assertEqual(client.get(old["original_url"]).content,payload)
            save(payload.replace(b"33",b"34"),document_id=a["id"])
            self.assertIn("34",query(a["id"])["excerpt"])
            self.assertIn("33",query(a["version"])["excerpt"])
            self.assertIn("33",client.get(old["preview_url"]).text)
            self.assertIn("待重试",client.get(base+"/documents/"+a["id"]).json()["status"])
