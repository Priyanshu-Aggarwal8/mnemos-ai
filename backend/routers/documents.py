import asyncio
import os
import tempfile
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete
from database import get_db
import models
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

from security import require_organization

router = APIRouter(prefix="/documents", tags=["Documents"])
_embeddings_model = None


def _get_embeddings_model():
    global _embeddings_model
    if _embeddings_model is None:
        from langchain_huggingface import HuggingFaceEmbeddings
        _embeddings_model = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    return _embeddings_model


def _extract_and_embed_pdf(tmp_path: str) -> list[tuple[str, list[float]]]:
    loader = PyPDFLoader(tmp_path)
    pages = loader.load()
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    chunks = text_splitter.split_documents(pages)
    if not chunks:
        return []
    embeddings_model = _get_embeddings_model()
    contents = [chunk.page_content for chunk in chunks]
    vectors = embeddings_model.embed_documents(contents)
    return list(zip(contents, vectors))


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db)
):
    if not file.filename or not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        pairs = await asyncio.to_thread(_extract_and_embed_pdf, tmp_path)
        db_chunks = []
        for chunk_content, vector in pairs:
            db_chunk = models.DocumentChunk(
                org_id=current_user.org_id,
                filename=file.filename,
                content=chunk_content,
                embedding=vector
            )
            db.add(db_chunk)
            db_chunks.append(db_chunk)

        await db.commit()
        return {"message": f"Successfully ingested {file.filename}", "chunks_created": len(db_chunks)}
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@router.get("")
async def list_documents(
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db)
):
    # Return grouped documents by filename for the organization
    stmt = select(models.DocumentChunk.filename, func.count(models.DocumentChunk.id).label('chunks'), func.max(models.DocumentChunk.created_at).label('latest')).where(models.DocumentChunk.org_id == current_user.org_id).group_by(models.DocumentChunk.filename)
    result = await db.execute(stmt)
    rows = result.all()
    docs = []
    for filename, chunks, latest in rows:
        docs.append({
            'filename': filename,
            'chunks': chunks,
            'latest_created_at': latest.isoformat() if latest else None
        })
    return docs


@router.delete("")
async def delete_document(
    filename: str,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db)
):
    # Delete all chunks for a filename in the organization
    if not filename:
        raise HTTPException(status_code=400, detail="filename query parameter required")

    stmt = delete(models.DocumentChunk).where(models.DocumentChunk.org_id == current_user.org_id, models.DocumentChunk.filename == filename)
    await db.execute(stmt)
    await db.commit()
    return {"message": f"Deleted document {filename}"}