# 📄 Visual RAG System for Data Analysis Reports (HWP/PPT)
> **Claude Code 전용 개발 문서 v3.0**  
> 대상 데이터: 한글 HWP / PowerPoint PPT (수십 장 분량)  
> 대상 사용자: 외부 사용자 최대 20명 (비공식 서비스)

---

## 1. 프로젝트 개요 (Overview)

본 프로젝트는 데이터 분석 보고서(HWP, PPT)의 표, 차트, 다이어그램 등 시각적 맥락의 손실을 방지하고 할루시네이션을 극소화하기 위한 **Zero-Parsing 기반의 Visual RAG(Vision-RAG) 파이프라인**을 구축한다.

텍스트 추출 방식(Text Chunking)을 완전히 배제하고, 문서의 각 페이지를 이미지로 변환하여 **ColBERT 스타일 멀티벡터(Multi-vector)** 기반으로 검색 및 생성한다.

최대 20명의 외부 사용자가 웹 UI를 통해 접근할 수 있도록 **API 키 인증, 요청 큐, Nginx HTTPS 리버스 프록시, Gemini 스타일 웹 UI**를 포함한다.

---

## 2. 시스템 아키텍처 및 데이터 흐름 (Architecture Flow)

### [Ingestion Pipeline — 배치 스크립트, 관리자 전용]
```
Admin Document (HWP / PPT)
  → LibreOffice CLI (headless, --convert-to pdf)       ← HWP/PPT 모두 동일 경로
  → pdf2image (to PNG, DPI=400, 1 Page = 1 Image)
  → 파일명 규칙: {원본명}_page_{N:03d}.png
  → vidore/colqwen2.5-v0.2 (Multi-vector Embedding, dim=128, GPU)
  → Qdrant Vector DB (multivector MAX_SIM 컬렉션, metadata: source_file / page_number / image_path)
```

### [Retrieval & Generation Pipeline — FastAPI 런타임]
```
외부 사용자 (브라우저)
  → HTTPS:443 (Nginx 리버스 프록시)
  → X-API-Key 헤더 검증 (Auth Middleware)
  → asyncio.Semaphore (동시 3개 제한)
  → vidore/colqwen2.5-v0.2 (Query Embedding, CPU)     ← GPU는 vLLM 전용
  → Qdrant MaxSim Search → Top-5 Page Images + Metadata
  → PNG 이미지 로드 (PIL.Image)
  → Prompt 조합 (System Prompt + 이미지×5 + 질문)
  → vLLM (Qwen/Qwen2.5-VL-7B-Instruct-AWQ, GPU)
  → 최종 답변 + 출처 명시 → 브라우저 응답
```

---

## 3. 기술 스택 및 환경 요구사항 (Tech Stack & Environment)

| 항목 | 스펙 |
|---|---|
| **Infrastructure** | GCP Compute Engine — L4 GPU × 1 (VRAM 24GB) |
| **OS** | Ubuntu 22.04 LTS |
| **System Deps** | `libreoffice-core`, `libreoffice-writer`, `libreoffice-impress`, `poppler-utils`, `fonts-nanum`, `nginx`, `certbot` |
| **Vector DB** | Qdrant (Docker, port 6333) |
| **Reverse Proxy** | Nginx (Docker, port 80/443) |
| **Retrieval Model** | `vidore/colqwen2.5-v0.2` (ColPali architecture, 3B, dim=128) |
| **Generation Model** | `Qwen/Qwen2.5-VL-7B-Instruct-AWQ` (4-bit AWQ, vLLM 서빙) |
| **Key Python Libs** | `colpali-engine>=0.3.14`, `vllm`, `qdrant-client`, `pdf2image`, `fastapi`, `uvicorn`, `torch`, `transformers>=5.0.0`, `pillow`, `python-multipart`, `python-dotenv` |

> ⚠️ **`byaldi` 사용 금지.** `colpali-engine` 으로만 ColQwen2.5를 로드할 것.

---

## 4. VRAM 할당 전략 (Critical — L4 24GB)

서빙 런타임과 인덱싱 프로세스는 반드시 분리 실행해야 한다.

| 프로세스 | ColQwen2.5 | Qwen2.5-VL-7B-AWQ | 예상 사용량 |
|---|---|---|---|
| **Ingestion (배치)** | GPU (~6GB) | 미로드 | ~6GB |
| **FastAPI 서빙 런타임** | **CPU** (쿼리 임베딩만, ~1-2초 허용) | GPU (~9GB + KV캐시 ~4GB) | ~13GB |

- 서빙 런타임에서 ColQwen2.5는 `device_map="cpu"`로 로드하여 GPU를 vLLM에 전용으로 양보한다.
- 인덱싱은 `python src/ingestion/indexer.py` 직접 실행으로만 수행하며, FastAPI 서버와 동시에 실행하지 않는다.

---

## 5. 디렉토리 구조 (Directory Structure)

Claude Code는 아래 구조를 준수하여 모듈을 분리 개발할 것.

```
visual-rag-project/
├── data/
│   ├── raw/                    # HWP, PPT 원본 파일
│   └── images/                 # 변환된 PNG 파일들
├── src/
│   ├── main.py                 # FastAPI 엔트리포인트 (서빙 전용)
│   ├── auth/
│   │   └── middleware.py       # API 키 검증 미들웨어
│   ├── ingestion/
│   │   ├── converter.py        # LibreOffice + pdf2image 변환 로직
│   │   └── indexer.py          # ColQwen2.5 임베딩 + Qdrant 적재 (배치 전용)
│   ├── retrieval/
│   │   └── searcher.py         # Qdrant MaxSim 검색 로직
│   ├── generation/
│   │   └── llm_client.py       # vLLM Qwen2.5-VL 추론 + 프롬프트 조합
│   ├── static/
│   │   └── index.html          # Gemini 스타일 단일 페이지 웹 UI
│   └── utils/
│       └── config.py           # 환경 변수 및 경로 관리
├── nginx/
│   └── nginx.conf              # Nginx 리버스 프록시 설정
├── .env                        # API 키 및 환경 변수 (git 제외)
├── .env.example                # 환경 변수 템플릿
├── setup.sh                    # 시스템 패키지 설치 스크립트
├── docker-compose.yml          # Qdrant + Nginx 컨테이너
└── requirements.txt
```

---

## 6. 단계별 개발 지시사항 (Implementation Steps for Claude Code)

---

### Phase 1: 인프라 및 환경 셋업

#### 1-1. `.env.example` — 환경 변수 템플릿

`.env.example` 파일을 생성하라. 실제 `.env` 파일은 이를 복사해서 값을 채운다.

```env
# ─── API 키 인증 ────────────────────────────────────────
# 관리자 키 (문서 업로드 + 채팅 모두 가능)
ADMIN_API_KEY=your-admin-secret-key-here

# 일반 사용자 키 (쉼표로 구분, 최대 20개)
USER_API_KEYS=user-key-001,user-key-002,user-key-003

# ─── 서비스 설정 ─────────────────────────────────────────
QDRANT_HOST=localhost
QDRANT_PORT=6333
COLLECTION_NAME=visual_rag

RAW_DATA_DIR=data/raw
IMAGE_DATA_DIR=data/images

RETRIEVAL_MODEL=vidore/colqwen2.5-v0.2
GENERATION_MODEL=Qwen/Qwen2.5-VL-7B-Instruct-AWQ

TOP_K=5
IMAGE_DPI=400

# ─── 서버 설정 ───────────────────────────────────────────
MAX_CONCURRENT_REQUESTS=3
REQUEST_TIMEOUT_SECONDS=180
APP_PORT=8000
```

#### 1-2. `docker-compose.yml` — Qdrant + Nginx

Qdrant와 Nginx를 함께 실행하도록 구성하라. FastAPI는 Docker 외부에서 직접 실행한다.

```yaml
services:
  qdrant:
    image: qdrant/qdrant:latest
    restart: unless-stopped
    ports:
      - "6333:6333"
      - "6334:6334"
    volumes:
      - ./qdrant_storage:/qdrant/storage

  nginx:
    image: nginx:alpine
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx/nginx.conf:/etc/nginx/nginx.conf:ro
      - ./nginx/certs:/etc/nginx/certs:ro       # SSL 인증서 마운트
    depends_on:
      - qdrant
```

#### 1-3. `nginx/nginx.conf` — 리버스 프록시

아래 스펙으로 Nginx 설정 파일을 작성하라.

- HTTP(80) → HTTPS(443) 리다이렉트
- HTTPS → FastAPI(8000) 프록시
- 요청 크기 제한: `client_max_body_size 100M` (파일 업로드 대비)
- 타임아웃: `proxy_read_timeout 200s` (LLM 응답 대기)
- 보안 헤더: `X-Frame-Options`, `X-Content-Type-Options`, `Strict-Transport-Security`
- SSL 인증서 경로: `/etc/nginx/certs/fullchain.pem`, `/etc/nginx/certs/privkey.pem`

> ⚠️ SSL 인증서는 Let's Encrypt(certbot) 또는 GCP Managed SSL Certificate로 발급 후 `nginx/certs/`에 배치할 것.  
> 개발/테스트 중에는 HTTP only 설정으로 먼저 구동하고, 도메인 연결 후 HTTPS를 활성화하라.

```nginx
# 참고 구조 (Claude Code가 이 스펙으로 작성할 것)
events { worker_connections 1024; }

http {
    client_max_body_size 100M;

    # HTTP → HTTPS 리다이렉트
    server {
        listen 80;
        server_name _;
        return 301 https://$host$request_uri;
    }

    # HTTPS → FastAPI 프록시
    server {
        listen 443 ssl;
        server_name _;

        ssl_certificate     /etc/nginx/certs/fullchain.pem;
        ssl_certificate_key /etc/nginx/certs/privkey.pem;

        proxy_read_timeout 200s;
        proxy_connect_timeout 10s;

        location / {
            proxy_pass http://host.docker.internal:8000;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;

            # 보안 헤더
            add_header X-Frame-Options "SAMEORIGIN";
            add_header X-Content-Type-Options "nosniff";
            add_header Strict-Transport-Security "max-age=31536000";
        }
    }
}
```

#### 1-4. `requirements.txt`

아래 패키지를 정확히 명시하라.

```
colpali-engine>=0.3.14
qdrant-client>=1.9.0
pdf2image>=1.17.0
fastapi>=0.110.0
uvicorn[standard]>=0.29.0
torch>=2.1.0
transformers>=5.0.0
pillow>=10.0.0
vllm>=0.4.0
python-multipart>=0.0.9
python-dotenv>=1.0.0
```

> `vllm`은 별도로 `pip install vllm`으로 설치하며, requirements.txt에는 참고용으로만 포함한다(CUDA 버전 의존성 때문).

#### 1-5. `setup.sh`

```bash
#!/bin/bash
set -e

apt-get update
apt-get install -y \
  libreoffice-core \
  libreoffice-writer \
  libreoffice-impress \
  libreoffice-calc \
  poppler-utils \
  fonts-nanum \
  fonts-nanum-coding \
  fonts-nanum-extra

fc-cache -fv
echo "Setup complete."
```

---

### Phase 2: 인증 및 접근제어 (`src/auth/`)

#### 2-1. `src/auth/middleware.py` — API 키 검증

아래 스펙을 정확히 구현하라.

- **키 종류 2가지**: `ADMIN_API_KEY` (업로드+채팅), `USER_API_KEYS` (채팅만)
- **검증 방식**: HTTP 헤더 `X-API-Key` 값 검사
- **FastAPI Dependency**로 구현하여 각 엔드포인트에 주입
- 인증 실패 시 `HTTP 401 Unauthorized` 반환
- 업로드 엔드포인트는 어드민 키만 허용

```python
# 구현 스펙 — Claude Code가 이 시그니처를 구현할 것
from fastapi import Security, HTTPException, status
from fastapi.security.api_key import APIKeyHeader
from src.utils.config import ADMIN_API_KEY, USER_API_KEYS

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

async def require_any_user(api_key: str = Security(api_key_header)) -> str:
    """일반 사용자 또는 어드민 키 허용 — /chat 엔드포인트용"""
    ...

async def require_admin(api_key: str = Security(api_key_header)) -> str:
    """어드민 키만 허용 — /upload 엔드포인트용"""
    ...
```

---

### Phase 3: Ingestion 파이프라인 (`src/ingestion/`)

#### 3-1. `converter.py` — 문서 → PNG 변환

아래 스펙을 정확히 구현하라.

- **입력**: 파일 경로 (HWP 또는 PPT, 확장자로 자동 구분)
- **처리**: `subprocess`로 LibreOffice headless 실행 → PDF 변환 → `pdf2image`로 PNG 변환
- **PPT 포함 모든 파일**을 LibreOffice 경로로 처리한다 (분기 없음, 일관성 우선)
- **출력 파일명 규칙**: `{원본파일명}_page_{N:03d}.png` (예: `보고서.hwp_page_001.png`)
- **DPI**: **400 고정** (함수 시그니처 기본값도 반드시 `dpi: int = 400`으로 설정)
- **저장 경로**: `data/images/` 하위에 원본 파일명과 동일한 서브디렉토리 생성
- **반환값**: 저장된 PNG 경로 리스트 (List[str])
- LibreOffice 변환 실패 시 `subprocess.CalledProcessError`를 raise하고 로그에 파일명을 출력하라.

```python
# 구현 참고 — Claude Code가 이 시그니처를 구현할 것
def convert_to_images(file_path: str, output_dir: str, dpi: int = 400) -> list[str]:
    """
    HWP/PPT 파일을 PNG 이미지 리스트로 변환.
    LibreOffice → PDF → pdf2image 순서로 처리.
    DPI는 반드시 400 이상 사용 (밀집 표/수치 보존).
    반환: 저장된 PNG 경로 리스트
    """
    ...
```

#### 3-2. `indexer.py` — 임베딩 및 Qdrant 적재

> ⚠️ **핵심 스펙 — 반드시 정확히 구현해야 함**

**ColQwen2.5 로드 (인덱싱 시 GPU 사용)**
```python
from colpali_engine.models import ColQwen2_5, ColQwen2_5Processor
import torch

model = ColQwen2_5.from_pretrained(
    "vidore/colqwen2.5-v0.2",
    torch_dtype=torch.bfloat16,
    device_map="cuda",
    attn_implementation="sdpa",
).eval()
processor = ColQwen2_5Processor.from_pretrained("vidore/colqwen2.5-v0.2")
```

**Qdrant 컬렉션 생성 — 멀티벡터 필수 설정**
```python
from qdrant_client import QdrantClient
from qdrant_client.models import (
    VectorParams,
    Distance,
    MultiVectorConfig,
    MultiVectorComparator,
)

client = QdrantClient(host="localhost", port=6333)

COLLECTION_NAME = "visual_rag"
VECTOR_DIM = 128  # ColQwen2.5 임베딩 차원 — 변경 금지

client.recreate_collection(
    collection_name=COLLECTION_NAME,
    vectors_config=VectorParams(
        size=VECTOR_DIM,
        distance=Distance.COSINE,
        multivector_config=MultiVectorConfig(
            comparator=MultiVectorComparator.MAX_SIM
        ),
    ),
)
```

**이미지 임베딩 및 upsert**
```python
from PIL import Image
from qdrant_client.models import PointStruct

def index_images(image_paths: list[str], source_file: str):
    """이미지 리스트를 임베딩하여 Qdrant에 적재"""
    for idx, img_path in enumerate(image_paths):
        image = Image.open(img_path).convert("RGB")
        page_number = idx + 1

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
```

> `generate_unique_id`는 파일명 해시 + 페이지 번호로 충돌 없는 int ID를 생성하는 헬퍼 함수를 작성하라.

---

### Phase 4: Retrieval 파이프라인 (`src/retrieval/`)

#### 4-1. `searcher.py` — Qdrant MaxSim 검색

> ⚠️ **서빙 런타임에서 ColQwen2.5는 반드시 CPU로 로드**

```python
from colpali_engine.models import ColQwen2_5, ColQwen2_5Processor
import torch

# 서빙 시 CPU 로드 — GPU는 vLLM 전용
_ret_model = ColQwen2_5.from_pretrained(
    "vidore/colqwen2.5-v0.2",
    torch_dtype=torch.float32,
    device_map="cpu",
).eval()
_ret_processor = ColQwen2_5Processor.from_pretrained("vidore/colqwen2.5-v0.2")
```

**검색 함수 스펙**

- `top_k` 기본값은 **5**로 설정한다.
- 보고서 특성상 데이터 표와 설명 텍스트가 앞뒤 페이지에 분리되어 있을 확률이 높으므로, 넓은 문맥을 모델에 전달한다.
- 반환값에는 실제 이미지 파일 경로와 출처용 메타데이터가 포함되어야 한다.

```python
from dataclasses import dataclass
from PIL import Image

@dataclass
class SearchResult:
    image: Image.Image
    source_file: str
    page_number: int
    image_path: str
    score: float

def search(query: str, top_k: int = 5) -> list[SearchResult]:
    """
    텍스트 쿼리 → ColQwen2.5 쿼리 임베딩 → Qdrant MaxSim 검색
    반환: SearchResult 리스트 (이미지 + 메타데이터 포함)
    """
    # 1. 쿼리 임베딩 (CPU)
    batch = _ret_processor.process_queries([query])
    with torch.no_grad():
        q_embeddings = _ret_model(**batch)
    query_vector = q_embeddings[0].cpu().float().numpy().tolist()

    # 2. Qdrant 검색
    results = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        limit=top_k,
    )

    # 3. 결과 조합 (이미지 로드 포함)
    return [
        SearchResult(
            image=Image.open(r.payload["image_path"]).convert("RGB"),
            source_file=r.payload["source_file"],
            page_number=r.payload["page_number"],
            image_path=r.payload["image_path"],
            score=r.score,
        )
        for r in results.points
    ]
```

---

### Phase 5: Generation 파이프라인 (`src/generation/`)

#### 5-1. `llm_client.py` — vLLM Qwen2.5-VL 추론

**모델 초기화 (싱글톤, 서버 시작 시 1회)**
```python
from vllm import LLM, SamplingParams

_llm = LLM(
    model="Qwen/Qwen2.5-VL-7B-Instruct-AWQ",
    quantization="awq",
    dtype="auto",
    gpu_memory_utilization=0.85,
    max_model_len=8192,
    limit_mm_per_prompt={"image": 5},
    trust_remote_code=True,
)

_sampling_params = SamplingParams(
    temperature=0.1,
    max_tokens=2048,
    repetition_penalty=1.05,
)
```

**프롬프트 조합 — vLLM Qwen2.5-VL 멀티모달 입력 형식**

> ⚠️ 아래 형식은 Qwen2.5-VL + vLLM의 정확한 입력 규격이다. 변경 금지.

```python
from PIL import Image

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
    "7. 출처 의무화: 답변의 모든 수치와 사실 끝에는 반드시 참조한 문서의 출처를 [파일명_페이지번호] 형식으로 명시하라. (예: 2026년 매출은 15% 상승했습니다 [분석보고서_p012].)"
)

def generate_answer(query: str, search_results: list) -> str:
    """
    검색된 이미지와 쿼리를 조합하여 vLLM으로 답변 생성.
    
    vLLM Qwen2.5-VL 멀티모달 입력 형식:
    - prompt 문자열 안에 이미지 자리를 <|vision_start|><|image_pad|><|vision_end|> 로 표시
    - multi_modal_data에 PIL.Image 리스트를 매핑
    """
    image_placeholder = "<|vision_start|><|image_pad|><|vision_end|>"

    image_blocks = []
    pil_images = []
    for i, result in enumerate(search_results):
        label = f"[문서 {i+1}: {result.source_file} — {result.page_number}페이지]"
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
```

---

### Phase 6: API 서빙 및 통합 (`src/main.py`)

FastAPI로 아래 엔드포인트를 구현하라.

**동시 요청 제어 — asyncio.Semaphore**

서버 시작 시 `asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)`를 전역으로 초기화하여, `/chat` 엔드포인트가 동시에 처리하는 요청을 최대 3개로 제한한다. 대기 중 타임아웃 초과 시 `HTTP 503 Service Unavailable`을 반환한다.

```python
import asyncio
from src.utils.config import MAX_CONCURRENT_REQUESTS, REQUEST_TIMEOUT_SECONDS

_semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
```

**`GET /`** — UI 서빙

- `src/static/index.html`을 반환한다.
- FastAPI `StaticFiles`로 `/static` 경로에 정적 파일을 마운트한다.

**`POST /upload`** — 문서 적재 (어드민 전용)

```python
@app.post("/upload")
async def upload(
    file: UploadFile,
    admin: str = Depends(require_admin)   # 어드민 키만 허용
):
```

- 파일을 `data/raw/`에 저장
- `converter.convert_to_images()` 호출 → PNG 생성
- `indexer.index_images()` 호출 → Qdrant 적재
- 응답: `{"status": "indexed", "file": 파일명, "pages": 페이지수}`
- ⚠️ 인덱싱 중에는 vLLM GPU 사용을 피하기 위해 동기 처리로 구현하고, Semaphore 획득 후 실행

**`POST /chat`** — 질의응답 (인증 사용자 전용)

```python
@app.post("/chat")
async def chat(
    body: ChatRequest,                    # {"query": "..."}
    user: str = Depends(require_any_user) # 어드민 또는 일반 키 허용
):
    try:
        async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
            async with _semaphore:
                results = await asyncio.to_thread(searcher.search, body.query, TOP_K)
                answer = await asyncio.to_thread(llm_client.generate_answer, body.query, results)
    except asyncio.TimeoutError:
        raise HTTPException(503, "요청이 너무 많습니다. 잠시 후 다시 시도해주세요.")

    sources = [{"file": r.source_file, "page": r.page_number} for r in results]
    return {"answer": answer, "sources": sources}
```

응답: `{"answer": "...", "sources": [{"file": "...", "page": N}]}`

**`GET /health`** — 헬스 체크 (인증 불필요)

- 응답: `{"status": "ok", "qdrant": "connected"}`

**MCP 래퍼 구조 (선택, 에이전트 확장용)**

```python
# [MCP 확장용 예약 구조 — 향후 구현]
# async def mcp_visual_rag_tool(query: str) -> str:
#     """
#     MCP Tool: Visual RAG 문서 검색 및 답변 생성
#     Args:
#         query: 사용자 질문 (한국어)
#     Returns:
#         답변 텍스트 (출처 포함)
#     """
#     results = searcher.search(query, top_k=5)
#     return llm_client.generate_answer(query, results)
```

---

### Phase 7: 사용자 웹 UI (`src/static/index.html`)

#### 7-1. 디자인 컨셉 — Gemini 스타일

단일 HTML 파일로 구현한다. 외부 CDN은 Google Fonts만 허용하며, JS 프레임워크 없이 **Vanilla JS + CSS**로 작성한다.

**레이아웃 구조**

```
┌─────────────────────────────────────────────────┐
│  [사이드바 — 260px]  │  [메인 채팅 영역]           │
│                      │                           │
│  ○ 로고 + 서비스명   │  ┌─ 채팅 메시지 스크롤 ──┐  │
│                      │  │                      │  │
│  [+ 새 대화]         │  │  user  ───────────▶  │  │
│                      │  │                      │  │
│  ─── 최근 대화 ───   │  │  ◀─── assistant      │  │
│  · 질문 미리보기 1   │  │   └─ 출처 카드들 ─┘  │  │
│  · 질문 미리보기 2   │  │                      │  │
│  · ...               │  └──────────────────────┘  │
│                      │                           │
│  [하단 여백]         │  ┌─ 입력창 + 전송버튼 ───┐  │
│                      │  │ 📎  질문을 입력하세요  │  │
│                      │  └───────────────────────┘  │
└─────────────────────────────────────────────────┘
```

#### 7-2. 구현 스펙 — Claude Code가 준수할 것

**기능 요구사항**

| 기능 | 상세 |
|---|---|
| API 키 입력 | 첫 방문 시 모달로 API 키 입력 요청, `sessionStorage`에 저장 |
| 새 대화 버튼 | 클릭 시 채팅창 초기화, 사이드바에 이전 대화 히스토리 누적 |
| 대화 히스토리 | 현재 세션 내 대화 목록을 사이드바에 표시, 클릭 시 해당 대화로 이동 |
| 메시지 전송 | Enter 키 또는 전송 버튼으로 `/chat` API 호출 |
| 스트리밍 효과 | API 응답 도착 후 타이핑 애니메이션으로 답변 표시 |
| 출처 카드 | 답변 아래 접이식(accordion) 출처 카드 표시 (파일명 + 페이지 번호) |
| 로딩 상태 | 요청 중 펄스 애니메이션 표시, 전송 버튼 비활성화 |
| 파일 업로드 | 📎 버튼 클릭 시 어드민 키 여부 확인 후 업로드 모달 표시 |
| 에러 처리 | 401(인증 실패), 503(서버 혼잡) 등 에러 메시지를 채팅창에 인라인으로 표시 |
| 반응형 | 모바일(768px 미만)에서 사이드바 숨김, 햄버거 메뉴로 전환 |

**디자인 요구사항**

| 항목 | 스펙 |
|---|---|
| 테마 | 다크 모드 기본, 우상단 토글로 라이트 모드 전환 |
| 배경색 (다크) | `#1e1e2e` (사이드바), `#181825` (메인) |
| 배경색 (라이트) | `#f8f8fc` (사이드바), `#ffffff` (메인) |
| 강조색 | `#8ab4f8` (Gemini 블루 계열, 버튼·링크·포커스) |
| 사용자 말풍선 | 우측 정렬, `#313244` (다크) / `#e8eaed` (라이트), 둥근 모서리 |
| 어시스턴트 말풍선 | 좌측 정렬, 배경 없음, 서비스 로고 아이콘 좌측 배치 |
| 출처 카드 | `border-left: 3px solid #8ab4f8`, 파일명 + 페이지 배지 |
| 폰트 | Google Fonts `Noto Sans KR` (본문) + `JetBrains Mono` (출처 파일명) |
| 입력창 | 하단 고정, 멀티라인 `textarea`, 최대 4줄, `Shift+Enter`로 줄바꿈 |
| 애니메이션 | 답변 타이핑 효과 (`setInterval` 기반), 메시지 등장 `fade-in` |

**API 연동 방식**

```javascript
// API 키는 sessionStorage에서 읽어 헤더로 전달
const response = await fetch('/chat', {
    method: 'POST',
    headers: {
        'Content-Type': 'application/json',
        'X-API-Key': sessionStorage.getItem('api_key')
    },
    body: JSON.stringify({ query: userMessage })
});

const data = await response.json();
// data.answer: 답변 텍스트
// data.sources: [{ file: "...", page: N }, ...]
```

---

## 8. Agent 주의사항 (Critical Notes for Claude Code)

| # | 규칙 | 이유 |
|---|---|---|
| 1 | **HWP 텍스트 추출 도구 사용 금지** (`hwp5txt`, `hwp5`, `hwplib` 등) | Zero-Parsing 원칙 위반 |
| 2 | **`byaldi` 사용 금지** | 유지보수 중단, colpali-engine과 충돌 가능 |
| 3 | **Qdrant 컬렉션은 반드시 `MultiVectorConfig(MAX_SIM)` 으로 생성** | 일반 단일 벡터 컬렉션은 MaxSim 검색 불가 |
| 4 | **서빙 런타임 ColQwen2.5는 `device_map="cpu"` 강제** | L4 VRAM을 vLLM 전용으로 확보 |
| 5 | **PPT도 LibreOffice 경로로 처리** | 코드 분기 최소화, 일관성 |
| 6 | **인덱싱(indexer.py)과 FastAPI 서버는 동시 실행 금지** | VRAM 이중 점유 방지 |
| 7 | **vLLM 프롬프트 이미지 플레이스홀더는 `<\|vision_start\|><\|image_pad\|><\|vision_end\|>` 형식 고정** | Qwen2.5-VL 토크나이저 규격 |
| 8 | **출처 메타데이터(`source_file`, `page_number`)는 Qdrant payload에 반드시 포함** | 답변 인용 근거 |
| 9 | **DPI는 반드시 400 고정** (`converter.py` 기본값 포함) | 밀집 표/수치 보존 |
| 10 | **top_k는 반드시 5 고정** (`searcher.py` 기본값, `/chat`, MCP 래퍼 모두) | 앞뒤 페이지 문맥 확보 |
| 11 | **`/upload`는 `require_admin` Dependency만 허용** | 일반 사용자 문서 업로드 방지 |
| 12 | **`/chat`은 `asyncio.Semaphore(3)` 으로 동시 요청 제한** | vLLM OOM 방지 |
| 13 | **웹 UI는 단일 `index.html`로 구현, JS 프레임워크 사용 금지** | 빌드 과정 없이 즉시 서빙 |
| 14 | **API 키는 sessionStorage에 저장 (localStorage 금지)** | 브라우저 탭 종료 시 자동 만료 |

---

## 9. 환경 변수 (`src/utils/config.py`)

```python
import os
from dotenv import load_dotenv

load_dotenv()

# 인증
ADMIN_API_KEY: str = os.environ["ADMIN_API_KEY"]
USER_API_KEYS: set[str] = set(os.getenv("USER_API_KEYS", "").split(","))
ALL_VALID_KEYS: set[str] = USER_API_KEYS | {ADMIN_API_KEY}

# Qdrant
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "visual_rag")

# 데이터 경로
RAW_DATA_DIR = os.getenv("RAW_DATA_DIR", "data/raw")
IMAGE_DATA_DIR = os.getenv("IMAGE_DATA_DIR", "data/images")

# 모델
RETRIEVAL_MODEL = os.getenv("RETRIEVAL_MODEL", "vidore/colqwen2.5-v0.2")
GENERATION_MODEL = os.getenv("GENERATION_MODEL", "Qwen/Qwen2.5-VL-7B-Instruct-AWQ")

# 검색 / 이미지
TOP_K = int(os.getenv("TOP_K", "5"))
IMAGE_DPI = int(os.getenv("IMAGE_DPI", "400"))

# 동시성
MAX_CONCURRENT_REQUESTS = int(os.getenv("MAX_CONCURRENT_REQUESTS", "3"))
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "180"))
```

---

## 10. 실행 순서 (Quick Start)

```bash
# 1. 시스템 패키지 설치
bash setup.sh

# 2. 환경 변수 설정
cp .env.example .env
# .env 파일에서 ADMIN_API_KEY, USER_API_KEYS 값 설정

# 3. Python 패키지 설치
pip install -r requirements.txt
pip install vllm  # CUDA 버전에 맞게 별도 설치

# 4. Qdrant + Nginx 실행
docker-compose up -d

# 5. 문서 인덱싱 (배치 — FastAPI 서버와 별도 실행)
python src/ingestion/indexer.py --input data/raw/

# 6. API 서버 실행 (인덱싱 완료 후)
uvicorn src.main:app --host 0.0.0.0 --port 8000

# 7. 접속 확인
# HTTP  : http://GCP_IP/           (Nginx → FastAPI → index.html)
# HTTPS : https://도메인/          (SSL 인증서 설치 후)
```

---

## 11. 사용자 배포 가이드 (외부 사용자용)

외부 사용자에게 아래 내용만 전달하면 된다.

```
접속 주소: https://도메인 또는 http://GCP_IP
API 키: 개별 발급된 키를 입력하세요

사용 방법:
1. 접속 후 API 키 입력 모달에 발급받은 키를 입력합니다.
2. 하단 입력창에 질문을 입력하고 Enter를 누릅니다.
3. 답변 아래 출처 카드에서 참조된 문서와 페이지를 확인합니다.
4. 새 대화 시작: 좌측 사이드바의 [+ 새 대화] 버튼을 클릭합니다.

주의: 파일 업로드 기능은 관리자 전용입니다.
```

---

*문서 버전: v3.0 | 최종 수정: 2026-04*
