"""
ColQwen2.5(GPU) → Qdrant 멀티벡터 적재 모듈.
배치 전용 — FastAPI 서버와 동시 실행 금지.

사용법:
    python src/ingestion/indexer.py --input data/raw/
    python src/ingestion/indexer.py --input data/raw/2025/
    python src/ingestion/indexer.py --input data/raw/파일.pptx
"""
import argparse
import hashlib
import logging
import os
import sys
from pathlib import Path

import torch
from colpali_engine.models import ColQwen2_5, ColQwen2_5_Processor
from PIL import Image
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    MultiVectorComparator,
    MultiVectorConfig,
    PointStruct,
    VectorParams,
)

# 프로젝트 루트를 경로에 추가 (직접 실행 시)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.utils.config import (
    COLLECTION_NAME,
    IMAGE_DATA_DIR,
    QDRANT_HOST,
    QDRANT_PORT,
    RETRIEVAL_MODEL,
)
from src.ingestion.converter import convert_to_images

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

VECTOR_DIM = 128  # ColQwen2.5 임베딩 차원 — 변경 금지


def generate_unique_id(source_file: str, page_number: int) -> int:
    """파일명 해시 + 페이지 번호로 충돌 없는 int ID 생성"""
    hash_int = int(hashlib.md5(source_file.encode()).hexdigest(), 16) % (10**12)
    return hash_int * 10000 + page_number


def load_model():
    """ColQwen2.5 GPU 로드 (인덱싱 전용)"""
    logger.info(f"ColQwen2.5 GPU 로드 중: {RETRIEVAL_MODEL}")
    model = ColQwen2_5.from_pretrained(
        RETRIEVAL_MODEL,
        torch_dtype=torch.bfloat16,
        device_map="cuda",
        attn_implementation="sdpa",
    ).eval()
    processor = ColQwen2_5_Processor.from_pretrained(RETRIEVAL_MODEL)
    logger.info("모델 로드 완료.")
    return model, processor


def create_collection(client: QdrantClient):
    """Qdrant 멀티벡터 컬렉션 생성 (이미 존재하면 재생성)"""
    existing = [c.name for c in client.get_collections().collections]
    if COLLECTION_NAME in existing:
        logger.info(f"기존 컬렉션 삭제 후 재생성: {COLLECTION_NAME}")
        client.delete_collection(COLLECTION_NAME)

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(
            size=VECTOR_DIM,
            distance=Distance.COSINE,
            multivector_config=MultiVectorConfig(
                comparator=MultiVectorComparator.MAX_SIM
            ),
        ),
    )
    logger.info(f"Qdrant 컬렉션 생성 완료: {COLLECTION_NAME} (dim={VECTOR_DIM}, MAX_SIM)")


def index_images(
    image_paths: list[str],
    source_file: str,
    model: ColQwen2_5,
    processor: ColQwen2_5_Processor,
    client: QdrantClient,
):
    """이미지 리스트를 임베딩하여 Qdrant에 적재"""
    for idx, img_path in enumerate(image_paths):
        page_number = idx + 1
        logger.info(f"  임베딩 중: {source_file} — {page_number}/{len(image_paths)}페이지")

        image = Image.open(img_path).convert("RGB")
        batch = processor.process_images([image]).to(model.device)

        with torch.no_grad():
            embeddings = model(**batch)

        # embeddings shape: (1, n_patches, 128)
        # Qdrant 멀티벡터는 List[List[float]] 형태 필요
        multi_vector = embeddings[0].cpu().float().numpy().tolist()

        client.upsert(
            collection_name=COLLECTION_NAME,
            points=[
                PointStruct(
                    id=generate_unique_id(source_file, page_number),
                    vector=multi_vector,
                    payload={
                        "source_file": source_file,
                        "page_number": page_number,
                        "image_path": img_path,
                    },
                )
            ],
        )

    logger.info(f"  Qdrant 적재 완료: {source_file} ({len(image_paths)}페이지)")


def collect_files(input_path: str) -> list[Path]:
    """입력 경로에서 HWP/PPT 파일 목록 수집"""
    p = Path(input_path)
    supported = {".hwp", ".ppt", ".pptx", ".odp"}

    if p.is_file():
        if p.suffix.lower() in supported:
            return [p]
        else:
            logger.warning(f"지원하지 않는 파일 형식: {p.name}")
            return []

    files = []
    for ext in supported:
        files.extend(p.rglob(f"*{ext}"))
    files.sort()
    return files


def main():
    parser = argparse.ArgumentParser(description="Visual RAG Indexer")
    parser.add_argument(
        "--input",
        required=True,
        help="인덱싱할 파일 또는 디렉토리 경로 (예: data/raw/)",
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="컬렉션을 삭제하고 재생성 (기존 데이터 초기화)",
    )
    args = parser.parse_args()

    # ─── 파일 목록 수집 ────────────────────────────────────────────────────
    files = collect_files(args.input)
    if not files:
        logger.error(f"처리할 파일이 없습니다: {args.input}")
        sys.exit(1)
    logger.info(f"처리 대상: {len(files)}개 파일")

    # ─── Qdrant 연결 ────────────────────────────────────────────────────────
    client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

    if args.recreate:
        create_collection(client)
    else:
        existing = [c.name for c in client.get_collections().collections]
        if COLLECTION_NAME not in existing:
            create_collection(client)

    # ─── 모델 로드 (GPU) ────────────────────────────────────────────────────
    model, processor = load_model()

    # ─── 파일별 처리 ────────────────────────────────────────────────────────
    image_output_dir = IMAGE_DATA_DIR
    os.makedirs(image_output_dir, exist_ok=True)

    for i, file_path in enumerate(files, 1):
        logger.info(f"[{i}/{len(files)}] 처리 시작: {file_path.name}")
        try:
            image_paths = convert_to_images(
                str(file_path), image_output_dir, dpi=400
            )
            index_images(
                image_paths, file_path.name, model, processor, client
            )
        except Exception as e:
            logger.error(f"처리 실패: {file_path.name} — {e}")
            continue

    total = client.get_collection(COLLECTION_NAME).points_count
    logger.info(f"\n인덱싱 완료. Qdrant 총 포인트 수: {total}")


if __name__ == "__main__":
    main()
