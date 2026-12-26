# SPDX-License-Identifier: MIT
"""No-op layout must retain the real author's complete package, not a look-alike ZIP."""
from copy import copy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from zipfile import ZipFile, ZIP_STORED
from PIL import Image
from docx import Document
from docx.shared import Mm
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from word_layout import apply_layout

Q="按照提供的规范排版 Word 论文正文"
RULE={"figures":{"fit":True,"align":"center"},"pagination":{"keep_captions":True}}

def initial(path):
    image=BytesIO();Image.new("RGB",(100,30),"#285682").save(image,"PNG");image.seek(0)
    doc=Document();doc.add_paragraph("Control image.");doc.add_picture(image,width=Mm(265))
    doc.add_paragraph("Figure 1. Time series.");doc.sections[0].footer.paragraphs[0].add_run("Stable footer")
    doc.save(path);return path

def run(src,dst,spec):
    r=run_request(Q,sources=[src,spec],destination=dst)
    assert r["status"]=="succeeded",r["nodes"]
    return r["artifacts"]["result_1"]["metadata"]["report"]

def decorate(raw):
    # Handed-off copy with unusual yet valid ZIP metadata and member order.
    dest=BytesIO()
    with ZipFile(BytesIO(raw)) as src,ZipFile(dest,"w") as z:
        z.comment=b"Author archive comment"
        for i,k in enumerate(reversed(src.namelist())):
            info=copy(src.getinfo(k));info.date_time=(2004,2,3,4,5,6);info.create_system=3
            info.comment=f"archived entry {i}".encode()
            if k=="word/document.xml":info.compress_type=ZIP_STORED
            z.writestr(info, src.read(k))
    return dest.getvalue()


def test_real_entry_preserves_whole_noop_package_not_new_timestamp_zip(tmp_path):
    s=initial(tmp_path/"source.docx");spec=tmp_path/"spec.json";before=s.read_bytes()
    spec.write_text(json.dumps({"name":"picture-fit","roles":{},"layout":RULE}))
    first=tmp_path/"first.docx";one=run(s,first,spec)
    assert one["unchanged"] is False and one["layout"]["figures"]["resized"] and first.read_bytes()!=before
    current=tmp_path/"author-copy.docx";current.write_bytes(decorate(first.read_bytes()));orig=current.read_bytes()
    # Move the serializer's clock beyond the ZIP two-second granularity.
    with patch("zipfile.time.localtime",return_value=time.struct_time((2040,8,10,12,14,16,4,223,-1))):
        out=tmp_path/"review-copy.docx";two=run(current,out,spec)
    assert two["unchanged"] is True and not two["layout"]["figures"]["resized"] and not two["layout"]["figures"]["aligned"]
    assert out.read_bytes()==orig==current.read_bytes() and s.read_bytes()==before
    assert two["source_sha256"]==sha256(orig).hexdigest()


def test_header_only_or_new_part_cannot_be_dropped_on_unchanged_body(tmp_path):
    s=initial(tmp_path/"source.docx");first,_=apply_layout(s.read_bytes(),{"sections":[{"index":1,"header":"Initial header"}]})
    changed,_=apply_layout(first,{"sections":[{"index":1,"header":"Additional header"}]})
    assert changed!=first
    with ZipFile(BytesIO(first)) as old,ZipFile(BytesIO(changed)) as new:
        assert old.read("word/document.xml")==new.read("word/document.xml")
        assert old.read("word/header1.xml")!=new.read("word/header1.xml")
    assert "Additional header" in [p.text for p in Document(BytesIO(changed)).sections[0].header.paragraphs]
    again,_=apply_layout(changed,{"sections":[{"index":1,"header":"Additional header"}]})
    assert again==changed
