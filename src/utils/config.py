import os
from dotenv import load_dotenv

load_dotenv()

# 인증
ADMIN_API_KEY: str = os.environ["ADMIN_API_KEY"]
USER_API_KEYS: set[str] = set(
    k.strip() for k in os.getenv("USER_API_KEYS", "").split(",") if k.strip()
)
ALL_VALID_KEYS: set[str] = USER_API_KEYS | {ADMIN_API_KEY}

# Qdrant
QDRANT_HOST: str = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT: int = int(os.getenv("QDRANT_PORT", "6333"))
COLLECTION_NAME: str = os.getenv("COLLECTION_NAME", "visual_rag")

# 데이터 경로
RAW_DATA_DIR: str = os.getenv("RAW_DATA_DIR", "data/raw")
IMAGE_DATA_DIR: str = os.getenv("IMAGE_DATA_DIR", "data/images")

# 모델
RETRIEVAL_MODEL: str = os.getenv("RETRIEVAL_MODEL", "vidore/colqwen2.5-v0.2")
GENERATION_MODEL: str = os.getenv("GENERATION_MODEL", "Qwen/Qwen2.5-VL-7B-Instruct-AWQ")

# 검색 / 이미지
TOP_K: int = int(os.getenv("TOP_K", "5"))
IMAGE_DPI: int = int(os.getenv("IMAGE_DPI", "400"))

# 동시성
MAX_CONCURRENT_REQUESTS: int = int(os.getenv("MAX_CONCURRENT_REQUESTS", "3"))
REQUEST_TIMEOUT_SECONDS: int = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "180"))
