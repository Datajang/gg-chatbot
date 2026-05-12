"""
vLLM Qwen2.5-VL-7B-Instruct-AWQ 추론 모듈.
멀티모달 입력 (이미지 × 5 + 텍스트 질문) → 답변 생성.
"""
import logging

from vllm import LLM, SamplingParams

from src.utils.config import GENERATION_MODEL

logger = logging.getLogger(__name__)

# ─── 시스템 프롬프트 ──────────────────────────────────────────────────────
SYSTEM_PROMPT = (
    "너는 60여 종의 공공/기업 데이터 분석 보고서(설문조사, 머신러닝, 네트워크 분석 등)를 읽고 해석하는 최고 수준의 데이터 애널리스트야. "
    "제공된 이미지들을 분석하여 사용자의 질문에 답하되, 할루시네이션(환각)을 막기 위해 아래의 [엄격한 시각적 분석 규칙]을 무조건 준수해."
    "\n\n[엄격한 시각적 분석 규칙]\n"
    "1. 근거의 제한: 반드시 제공된 이미지 내의 수치와 팩트에만 기반해야 하며, 네가 가진 외부 지식이나 상식으로 새로운 개념을 지어내거나 추론하지 마라.\n"
    "2. 마스킹 데이터 보존: 기업명이나 데이터에 'ooo' 또는 '*' 처리된 부분(예: 와이즈ooo)이 있다면 절대 임의로 이름을 유추하지 말고 마스킹된 텍스트 그대로 출력하라.\n"
    "3. 밀집된 표(Matrix Table) 읽기: 복잡한 점수/수치 표를 읽을 때는 반드시 행(Row)의 헤더와 열(Column)의 헤더가 교차하는 지점을 두 번 확인하여 열 밀림(Column Shifting) 오독이 없도록 하라. 결측치 칸의 '-' 표시는 '데이터 없음'으로 해석하라.\n"
    "4. 시각적 노이즈 무시: 문서 상/하단에 적힌 페이지 번호(예: - 4 -)는 분석 데이터에 포함시키지 마라.\n"
    "5. 워드클라우드 취급 주의: 단어가 흩어져 있는 워드클라우드 이미지가 있을 경우 단어 크기로 순위를 임의로 짐작하지 마라. 반드시 그 주변에 있는 정형화된 요약표(순위/언급수 표)의 수치를 우선하여 답변하라.\n"
    "6. 차트/산점도 요약: 차트나 점이 많은 산점도(Scatter plot)가 있을 경우, 개별 점의 개수를 세지 말고 X/Y축의 기준값과 전반적인 경향성만 요약하라.\n"
    "7. 출처 의무화: 답변의 모든 수치와 사실 끝에는 반드시 참조한 문서의 출처를 [파일명_p페이지번호] 형식으로 명시하라. (예: 2026년 매출은 15% 상승했습니다 [분석보고서_p012].)"
)

# ─── vLLM 모델 초기화 (싱글톤, 서버 시작 시 1회) ─────────────────────────
logger.info(f"vLLM 모델 로드 중: {GENERATION_MODEL}")
_llm = LLM(
    model=GENERATION_MODEL,
    quantization="awq_marlin",
    dtype="float16",
    gpu_memory_utilization=0.80,
    max_model_len=8192,
    limit_mm_per_prompt={"image": 5},
    trust_remote_code=True,
    mm_processor_kwargs={
        "min_pixels": 256 * 28 * 28,   # 최소 256 patches
        "max_pixels": 1024 * 28 * 28,  # 최대 1024 patches (기본값 1280에서 축소)
    },
)

_sampling_params = SamplingParams(
    temperature=0.1,
    max_tokens=2048,
    repetition_penalty=1.05,
)
logger.info("vLLM 모델 로드 완료.")


def generate_answer(query: str, search_results: list) -> str:
    """
    검색된 이미지와 쿼리를 조합하여 vLLM으로 답변 생성.

    vLLM Qwen2.5-VL 멀티모달 입력 형식:
    - prompt 문자열 안에 이미지 자리를 <|vision_start|><|image_pad|><|vision_end|> 로 표시
    - multi_modal_data에 PIL.Image 리스트를 매핑

    Args:
        query: 사용자 질문
        search_results: SearchResult 리스트 (searcher.search() 반환값)

    Returns:
        답변 텍스트 (출처 포함)
    """
    # Qwen2.5-VL 이미지 플레이스홀더 — 변경 금지
    image_placeholder = "<|vision_start|><|image_pad|><|vision_end|>"

    image_blocks = []
    pil_images = []

    for i, result in enumerate(search_results):
        label = f"[문서 {i + 1}: {result.source_file} — {result.page_number}페이지]"
        image_blocks.append(f"{label}\n{image_placeholder}")
        pil_images.append(result.image)

    images_text = "\n\n".join(image_blocks)

    prompt = (
        f"<|im_start|>system\n{SYSTEM_PROMPT}<|im_end|>\n"
        f"<|im_start|>user\n"
        f"{images_text}\n\n"
        f"질문: {query}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )

    inputs = {
        "prompt": prompt,
        "multi_modal_data": {"image": pil_images},
    }

    outputs = _llm.generate([inputs], _sampling_params)
    return outputs[0].outputs[0].text.strip()
