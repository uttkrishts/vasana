"""Vector store operations endpoints."""

import json
from typing import Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile

from backend.core.services.pdf_extractor import PDFExtractor
from backend.core.services.retriever_service import VectorStore

router = APIRouter(tags=["vector-store"])

# Instantiate services
extractor = PDFExtractor()
store = VectorStore()


@router.post("/vector-store/upload/")
async def upload_document(files: List[UploadFile] = File(...)):
    responses = []
    for file in files:
        if not file.filename:
            continue
        try:
            filename = file.filename.lower()
            file_bytes = await file.read()

            # --- 1. PDF CHECK ONLY ---
            if filename.endswith(".pdf"):
                # Use your PDF extractor
                result = extractor.extract_from_bytes(
                    file_bytes, filename=file.filename
                )
                text = result.markdown_text or result.original_text

            else:
                # --- 2. EVERYTHING ELSE = TREAT AS TEXT ---
                try:
                    text = file_bytes.decode("utf-8", errors="replace")
                except Exception:
                    responses.append(
                        {
                            "filename": file.filename,
                            "status": "failed",
                            "reason": "File is not valid text (unable to decode UTF-8)",
                        }
                    )
                    continue

            metadata = {"filename": file.filename}

            result = store.add_document(text=text, metadata=metadata)

            responses.append(
                {
                    "filename": file.filename,
                    "status": "success",
                    "chunks_added": result["added_chunks"],
                    "metadata": metadata,
                }
            )

        except Exception as e:
            responses.append(
                {"filename": file.filename, "status": "error", "reason": str(e)}
            )

    return {
        "total_files": len(files),
        "processed": len(responses),
        "results": responses,
    }


@router.get("/vector-store/search")
async def search_vector_store(query: str, k: int = 3, filter: Optional[str] = None):
    try:
        filter_dict: Dict = {}

        # Parse filter JSON if provided
        if filter:
            try:
                filter_dict = json.loads(filter)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="Invalid filter JSON")

        # Decide search mode
        if filter_dict:
            results = store.filter(query=query, filter_dict=filter_dict)
        else:
            results = store.search(query=query, k=k)

        return {
            "status": "success",
            "results": [
                {
                    "text": r.page_content,
                    "metadata": r.metadata,
                    "similarity_score": float(r.score),
                }
                for r in results
            ],
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
