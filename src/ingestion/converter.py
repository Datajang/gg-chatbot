"""
LibreOffice headless → PDF → pdf2image(PNG) 변환 모듈.
HWP, PPT 모두 동일한 LibreOffice 경로로 처리.
"""
import logging
import os
import subprocess
import tempfile
from pathlib import Path

from pdf2image import convert_from_path
from PIL import Image

logger = logging.getLogger(__name__)


def convert_to_images(file_path: str, output_dir: str, dpi: int = 400) -> list[str]:
    """
    HWP/PPT 파일을 PNG 이미지 리스트로 변환.
    LibreOffice → PDF → pdf2image 순서로 처리.
    DPI는 반드시 400 이상 사용 (밀집 표/수치 보존).

    Args:
        file_path: 변환할 파일 경로 (HWP 또는 PPT)
        output_dir: PNG 저장 루트 디렉토리 (data/images/)
        dpi: 변환 해상도 (기본값 400 — 변경 금지)

    Returns:
        저장된 PNG 경로 리스트 (정렬된 순서)
    """
    src = Path(file_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"파일을 찾을 수 없습니다: {file_path}")

    # 출력 서브디렉토리: data/images/{원본파일명}/
    file_stem = src.name  # 확장자 포함 (예: 보고서.pptx)
    dest_dir = Path(output_dir) / file_stem
    dest_dir.mkdir(parents=True, exist_ok=True)

    # ─── LibreOffice → PDF ─────────────────────────────────────────────────
    with tempfile.TemporaryDirectory() as tmp_dir:
        logger.info(f"LibreOffice 변환 시작: {src.name}")
        try:
            subprocess.run(
                [
                    "libreoffice",
                    "--headless",
                    "--convert-to", "pdf",
                    "--outdir", tmp_dir,
                    str(src),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as e:
            logger.error(f"LibreOffice 변환 실패: {src.name}\nstderr: {e.stderr}")
            raise

        # 변환된 PDF 파일 탐색 (동일 stem, .pdf 확장자)
        pdf_files = list(Path(tmp_dir).glob("*.pdf"))
        if not pdf_files:
            raise FileNotFoundError(
                f"LibreOffice 변환 후 PDF가 생성되지 않았습니다: {src.name}"
            )
        pdf_path = pdf_files[0]
        logger.info(f"PDF 변환 완료: {pdf_path.name}")

        # ─── pdf2image → PNG (청크 단위 처리 — 대용량 파일 RAM 보호) ──────
        # PDF 총 페이지 수 파악 (이미지 로드 없이)
        from pdf2image import pdfinfo_from_path
        info = pdfinfo_from_path(str(pdf_path))
        total_pages = info["Pages"]

        logger.info(f"PNG 변환 시작 (DPI={dpi}, 총 {total_pages}페이지): {pdf_path.name}")

        saved_paths: list[str] = []
        chunk_size = 10  # 한 번에 변환할 최대 페이지 수
        for chunk_start in range(1, total_pages + 1, chunk_size):
            chunk_end = min(chunk_start + chunk_size - 1, total_pages)
            logger.info(f"  청크 변환: {chunk_start}–{chunk_end} / {total_pages}페이지")
            chunk_pages: list[Image.Image] = convert_from_path(
                str(pdf_path),
                dpi=dpi,
                first_page=chunk_start,
                last_page=chunk_end,
            )
            for i, page_img in enumerate(chunk_pages):
                page_num = chunk_start + i
                png_name = f"{file_stem}_page_{page_num:03d}.png"
                png_path = dest_dir / png_name
                page_img.save(str(png_path), "PNG")
                saved_paths.append(str(png_path))
                page_img.close()  # PIL 이미지 즉시 해제
            del chunk_pages  # 청크 메모리 해제

    logger.info(f"PNG 변환 완료: {len(saved_paths)}페이지 → {dest_dir}")
    return saved_paths
