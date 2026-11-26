"""RFP upload, samples, document text and parsing."""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import RFP, Account, Opportunity, new_id
from app.schemas.api import RFPDocumentOut, RFPOut, SampleOut
from app.services.document_parser import SUPPORTED_TYPES, DocumentParseError, parse_document
from app.services.seed import sample_pdf_path
from app.services.workflows import load_sample, register_rfp, samples

router = APIRouter(prefix="/api/rfps", tags=["rfps"])
MAX_UPLOAD_BYTES = 15 * 1024 * 1024


@router.get("/samples", response_model=list[SampleOut])
def list_samples(db: Session = Depends(get_db)):
    out = []
    for s in samples():
        acct = db.get(Account, s["account_id"])
        out.append(SampleOut(customer=acct.name, industry=acct.industry, **{k: s[k] for k in SampleOut.model_fields if k in s}))
    return out


@router.get("/samples/{key}/preview", response_model=RFPDocumentOut)
def preview_sample(key: str):
    path = sample_pdf_path(key)
    if not path.exists():
        raise HTTPException(404, "Sample not found")
    doc = parse_document(path)
    return RFPDocumentOut(rfp_id=f"sample:{key}", filename=doc.filename, page_count=doc.page_count, pages=doc.pages)


@router.get("/samples/{key}/file")
def sample_file(key: str):
    path = sample_pdf_path(key)
    if not path.exists():
        raise HTTPException(404, "Sample not found")
    return FileResponse(path, media_type="application/pdf", filename=path.name)


@router.post("/samples/{key}/load", response_model=RFPOut, status_code=201)
def load_sample_rfp(key: str, db: Session = Depends(get_db)):
    try:
        rfp = load_sample(db, key)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    db.commit()
    return rfp


@router.post("/upload", response_model=RFPOut, status_code=201)
async def upload_rfp(
    file: UploadFile = File(...),
    account_id: str | None = Form(None),
    opportunity_id: str | None = Form(None),
    opportunity_name: str | None = Form(None),
    db: Session = Depends(get_db),
):
    ext = Path(file.filename or "").suffix.lower().lstrip(".")
    if ext not in SUPPORTED_TYPES:
        raise HTTPException(415, f"Unsupported file type '.{ext}'. Upload PDF, DOCX or TXT.")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File exceeds 15 MB limit")
    if not data:
        raise HTTPException(400, "Empty file")
    with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        parse_document(tmp_path, file.filename)  # validate readability before registering
    except DocumentParseError as exc:
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(422, str(exc)) from exc
    if opportunity_id:
        if not db.get(Opportunity, opportunity_id):
            raise HTTPException(404, "Opportunity not found")
    else:
        acct_id = account_id or "ACC-NSL"
        if not db.get(Account, acct_id):
            raise HTTPException(404, "Account not found")
        opp = Opportunity(id=new_id("OPP"), account_id=acct_id, name=opportunity_name or f"RFP — {Path(file.filename).stem}", stage="Proposal Development")
        db.add(opp)
        db.flush()
        opportunity_id = opp.id
    rfp = register_rfp(db, opportunity_id, tmp_path, Path(file.filename).name, Path(file.filename).stem.replace("_", " "))
    tmp_path.unlink(missing_ok=True)
    db.commit()
    return rfp


@router.get("/{rfp_id}", response_model=RFPOut)
def get_rfp(rfp_id: str, db: Session = Depends(get_db)):
    rfp = db.get(RFP, rfp_id)
    if not rfp:
        raise HTTPException(404, "RFP not found")
    return rfp


@router.post("/{rfp_id}/parse", response_model=RFPDocumentOut)
def parse_rfp(rfp_id: str, db: Session = Depends(get_db)):
    rfp = db.get(RFP, rfp_id)
    if not rfp:
        raise HTTPException(404, "RFP not found")
    try:
        doc = parse_document(rfp.file_path, rfp.filename)
    except DocumentParseError as exc:
        raise HTTPException(422, str(exc)) from exc
    rfp.pages, rfp.page_count, rfp.raw_text = doc.pages, doc.page_count, doc.full_text
    if rfp.status == "Uploaded":
        rfp.status = "Parsed"
    db.commit()
    return RFPDocumentOut(rfp_id=rfp.id, filename=rfp.filename, page_count=doc.page_count, pages=doc.pages)


@router.get("/{rfp_id}/document", response_model=RFPDocumentOut)
def get_document(rfp_id: str, db: Session = Depends(get_db)):
    rfp = db.get(RFP, rfp_id)
    if not rfp:
        raise HTTPException(404, "RFP not found")
    if not rfp.pages:
        return parse_rfp(rfp_id, db)
    return RFPDocumentOut(rfp_id=rfp.id, filename=rfp.filename, page_count=rfp.page_count or len(rfp.pages), pages=rfp.pages)


@router.get("/{rfp_id}/file")
def get_file(rfp_id: str, db: Session = Depends(get_db)):
    rfp = db.get(RFP, rfp_id)
    if not rfp or not Path(rfp.file_path).exists():
        raise HTTPException(404, "RFP file not found")
    media = {"pdf": "application/pdf", "txt": "text/plain",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}[rfp.file_type]
    return FileResponse(rfp.file_path, media_type=media, filename=rfp.filename)
