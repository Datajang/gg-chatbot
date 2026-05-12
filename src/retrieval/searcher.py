"""
ColQwen2.5(CPU) → Qdrant MaxSim 검색 모듈.
서빙 런타임 전용 — ColQwen2.5는 반드시 CPU로 로드하여 GPU를 vLLM에 전용으로 양보.
"""
import logging
from dataclasses import dataclass

import torch
from colpali_engine.models import ColQwen2_5, ColQwen2_5_Processor

# Workaround: transformers 5.5+ 버그 — qwen2_vl이 MoE 매핑에 없어서 KeyError 발생.
# _convert_peft_config_moe에 early-return이 없으므로 함수 자체를 패치.
try:
    import transformers.integrations.peft as _peft_mod
    _orig_moe_fn = getattr(_peft_mod, "_convert_peft_config_moe", None)
    if _orig_moe_fn is not None:
        _moe_mapping = getattr(_peft_mod, "_MOE_TARGET_MODULE_MAPPING", {})
        def _safe_convert_moe(peft_config, model_type, _orig=_orig_moe_fn, _map=_moe_mapping):
            if model_type not in _map:
                return peft_config
            return _orig(peft_config, model_type)
        _peft_mod._convert_peft_config_moe = _safe_convert_moe
except Exception:
    pass

from PIL import Image
from qdrant_client import QdrantClient

from src.utils.config import (
    COLLECTION_NAME,
    QDRANT_HOST,
    QDRANT_PORT,
    RETRIEVAL_MODEL,
    TOP_K,
)

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    image: Image.Image
    source_file: str
    page_number: int
    image_path: str
    score: float


def _load_retrieval_model() -> tuple[ColQwen2_5, ColQwen2_5_Processor]:
    """서빙 시 CPU 로드 — GPU는 vLLM 전용"""
    logger.info(f"ColQwen2.5 CPU 로드 중: {RETRIEVAL_MODEL}")
    model = ColQwen2_5.from_pretrained(
        RETRIEVAL_MODEL,
        torch_dtype=torch.float16,
        device_map="cpu",
    ).eval()
    processor = ColQwen2_5_Processor.from_pretrained(RETRIEVAL_MODEL)
    logger.info("Retrieval 모델 로드 완료 (CPU).")
    return model, processor


# 서버 시작 시 1회 로드 (싱글톤)
_ret_model, _ret_processor = _load_retrieval_model()
_client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)


def search(query: str, top_k: int = TOP_K) -> list[SearchResult]:
    """
    텍스트 쿼리 → ColQwen2.5 쿼리 임베딩 → Qdrant MaxSim 검색.

    Args:
        query: 사용자 질문 (한국어)
        top_k: 반환할 결과 수 (기본값 5 — 변경 금지)

    Returns:
        SearchResult 리스트 (이미지 + 메타데이터 포함)
    """
    # 1. 쿼리 임베딩 (CPU)
    batch = _ret_processor.process_queries([query])
    with torch.no_grad():
        q_embeddings = _ret_model(**batch)
    query_vector = q_embeddings[0].cpu().float().numpy().tolist()

    # 2. Qdrant MaxSim 검색
    results = _client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        limit=top_k,
    )

    # 3. 결과 조합 (이미지 로드 포함)
    search_results = []
    for r in results.points:
        try:
            image = Image.open(r.payload["image_path"]).convert("RGB")
        except Exception as e:
            logger.warning(f"이미지 로드 실패: {r.payload['image_path']} — {e}")
            continue

        search_results.append(
            SearchResult(
                image=image,
                source_file=r.payload["source_file"],
                page_number=r.payload["page_number"],
                image_path=r.payload["image_path"],
                score=r.score,
            )
        )

    return search_results
