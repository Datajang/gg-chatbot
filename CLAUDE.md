# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Visual RAG (Retrieval-Augmented Generation) system for Korean government data analysis reports. No text extraction is performed — document pages are converted to PNG images and retrieved visually using ColQwen2.5 multi-vector embeddings (ColBERT-style MAX_SIM), then answered by Qwen2.5-VL-7B-Instruct-AWQ via vLLM.

**Target hardware:** GCP L4 GPU (24GB VRAM)

## Commands

### Environment setup (first time)

```bash
# 1. System dependencies (requires reboot after)
sudo bash setup.sh && sudo reboot

# 2. After reboot, verify GPU
nvidia-smi

# 3. Install uv (if not present)
curl -LsSf https://astral.sh/uv/install.sh | sh

# 4. Python deps (core) + vLLM (CUDA must be ready)
uv sync
uv pip install vllm

# 5. Configure environment
cp .env.example .env
# Edit .env: set ADMIN_API_KEY and USER_API_KEYS

# 6. Start infrastructure
docker-compose up -d
```

### Indexing (one-time batch, before starting the server)

```bash
# Index all files under data/raw/
uv run python src/ingestion/indexer.py --input data/raw/

# Index a specific subdirectory or single file
uv run python src/ingestion/indexer.py --input data/raw/2025/
uv run python src/ingestion/indexer.py --input data/raw/파일.pptx

# Recreate collection (drops existing data)
uv run python src/ingestion/indexer.py --input data/raw/ --recreate
```

### Running the server

```bash
# CRITICAL: Indexer and server must NEVER run simultaneously (VRAM conflict)
# --no-sync: vllm is installed via uv pip install (not tracked in pyproject.toml)
uv run --no-sync uvicorn src.main:app --host 0.0.0.0 --port 8000
```

### HTTPS setup (after DNS propagation)

```bash
bash enable_https.sh your.domain.com
```

## Architecture

### Data flow

```
PPTX/HWP → LibreOffice (headless) → PDF → pdf2image (DPI=400) → PNG
PNG → ColQwen2.5 (GPU during indexing) → multi-vector embeddings → Qdrant
Query → ColQwen2.5 (CPU during serving) → MaxSim search → top-5 PNGs
top-5 PNGs + query → Qwen2.5-VL-7B-AWQ (vLLM, GPU) → answer
```

### VRAM allocation strategy

- **Indexing phase**: ColQwen2.5 on GPU (`device_map="cuda"`, `bfloat16`, ~6GB). Server must be stopped.
- **Serving phase**: ColQwen2.5 on CPU (`device_map="cpu"`, `float32`), vLLM takes full GPU (~13GB). The two phases are mutually exclusive.

### Qdrant collection

Uses `MultiVectorConfig(comparator=MultiVectorComparator.MAX_SIM)` — a regular single-vector collection will not work with ColQwen2.5 embeddings. Vector dim is fixed at 128. Point IDs are deterministic: `md5(source_file)[:12_digits] * 10000 + page_number`.

### Module layout

```
src/
  main.py                  # FastAPI app — /upload (admin), /chat (user), /health
  auth/middleware.py        # X-API-Key header — require_any_user / require_admin
  utils/config.py          # Typed constants loaded from .env
  ingestion/
    converter.py           # LibreOffice → PDF → PNG (convert_to_images)
    indexer.py             # ColQwen2.5 GPU → Qdrant (CLI entry point)
  retrieval/
    searcher.py            # ColQwen2.5 CPU singleton + Qdrant MaxSim search
  generation/
    llm_client.py          # vLLM singleton + prompt formatting for Qwen2.5-VL
  static/index.html        # Single-file web UI (Vanilla JS, Catppuccin Mocha theme)
```

### Infrastructure

- **Qdrant + Nginx** run in Docker containers (`docker-compose.yml`).
- **FastAPI** runs on the host (not in Docker) so it can access the GPU.
- Nginx reaches FastAPI via `host.docker.internal` (mapped via `extra_hosts: host.docker.internal:host-gateway`).
- Raw data is at `data/raw/` which symlinks to `/home/Seungil/chatbot/Data`.

### Key implementation constraints

- `IMAGE_DPI=400` — do not lower; needed for dense Korean tables and small numbers.
- `TOP_K=5` — hard limit on images sent to vLLM per query (model's `limit_mm_per_prompt`).
- Qwen2.5-VL image placeholder is exactly `<|vision_start|><|image_pad|><|vision_end|>` — do not change.
- `asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)` in `main.py` prevents concurrent GPU contention.
- `asyncio.timeout(REQUEST_TIMEOUT_SECONDS)` wraps the entire search+generate pipeline; returns 503 on timeout.
- Singletons in `searcher.py` and `llm_client.py` are loaded at module import time (server startup).

### Authentication

API key passed as `X-API-Key` header. `ADMIN_API_KEY` allows upload + chat. `USER_API_KEYS` (comma-separated in `.env`) allows chat only. Changing `.env` requires server restart.
