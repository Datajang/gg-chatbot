"""
Visual RAG System — FastAPI 엔트리포인트.
서빙 전용. 인덱싱(indexer.py)과 동시 실행 금지.
"""
import asyncio
import logging
import os
import shutil
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from qdrant_client import QdrantClient

from src.auth.middleware import require_admin, require_any_user
from src.generation import llm_client
from src.retrieval import searcher
from src.utils.config import (
    COLLECTION_NAME,
    MAX_CONCURRENT_REQUESTS,
    QDRANT_HOST,
    QDRANT_PORT,
    RAW_DATA_DIR,
    IMAGE_DATA_DIR,
    REQUEST_TIMEOUT_SECONDS,
    TOP_K,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Visual RAG System", version="1.0.0")

# 정적 파일 마운트
app.mount(
    "/static",
    StaticFiles(directory=str(Path(__file__).parent / "static")),
    name="static",
)

# 동시 요청 제어 — asyncio.Semaphore
_semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)


# ─── Pydantic 모델 ────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    query: str


# ─── 엔드포인트 ───────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def serve_ui():
    """Gemini 스타일 웹 UI 서빙"""
    return FileResponse(str(Path(__file__).parent / "static" / "index.html"))


@app.get("/health")
async def health():
    """헬스 체크 — 인증 불필요"""
    try:
        client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
        client.get_collections()
        qdrant_status = "connected"
    except Exception as e:
        logger.warning(f"Qdrant 연결 실패: {e}")
        qdrant_status = "disconnected"
    return {"status": "ok", "qdrant": qdrant_status}


@app.post("/upload")
async def upload(
    file: UploadFile,
    admin: str = Depends(require_admin),
):
    """
    문서 적재 — 어드민 전용.
    파일 저장 → LibreOffice 변환 → Qdrant 인덱싱.
    인덱싱 중 GPU 충돌 방지를 위해 Semaphore 획득 후 동기 처리.
    """
    raw_dir = Path(RAW_DATA_DIR)
    raw_dir.mkdir(parents=True, exist_ok=True)
    img_dir = Path(IMAGE_DATA_DIR)
    img_dir.mkdir(parents=True, exist_ok=True)

    # 파일 저장
    dest_path = raw_dir / file.filename
    with open(dest_path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    logger.info(f"파일 저장 완료: {dest_path}")

    async with _semaphore:
        try:
            # 변환 (LibreOffice → PNG)
            from src.ingestion.converter import convert_to_images
            image_paths = await asyncio.to_thread(
                convert_to_images, str(dest_path), str(img_dir)
            )

            # 인덱싱 (ColQwen2.5 GPU → Qdrant)
            from src.ingestion.indexer import (
                index_images,
                load_model,
                create_collection,
            )
            from qdrant_client import QdrantClient as _QClient
            _client = _QClient(host=QDRANT_HOST, port=QDRANT_PORT)
            existing = [c.name for c in _client.get_collections().collections]
            if COLLECTION_NAME not in existing:
                create_collection(_client)

            model, processor = await asyncio.to_thread(load_model)
            await asyncio.to_thread(
                index_images, image_paths, file.filename, model, processor, _client
            )
        except Exception as e:
            logger.error(f"업로드 처리 실패: {file.filename} — {e}")
            raise HTTPException(status_code=500, detail=f"처리 실패: {str(e)}")

    return {
        "status": "indexed",
        "file": file.filename,
        "pages": len(image_paths),
    }


@app.post("/chat")
async def chat(
    body: ChatRequest,
    user: str = Depends(require_any_user),
):
    """
    질의응답 — 인증된 사용자 전용.
    동시 요청 3개 제한, 타임아웃 180초.
    """
    try:
        async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
            async with _semaphore:
                results = await asyncio.to_thread(
                    searcher.search, body.query, TOP_K
                )
                if not results:
                    return {
                        "answer": "관련 문서를 찾을 수 없습니다. 다른 질문을 시도해주세요.",
                        "sources": [],
                    }
                answer = await asyncio.to_thread(
                    llm_client.generate_answer, body.query, results
                )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=503,
            detail="요청이 너무 많습니다. 잠시 후 다시 시도해주세요.",
        )

    sources = [
        {"file": r.source_file, "page": r.page_number}
        for r in results
    ]
    return {"answer": answer, "sources": sources}
