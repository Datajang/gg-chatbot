#!/bin/bash
# Visual RAG System — System Setup Script
# Ubuntu 22.04 LTS + GCP L4 GPU
set -e

echo "=========================================="
echo "  Visual RAG System Setup"
echo "=========================================="

# ─── 1. NVIDIA 드라이버 + CUDA 12.4 ───────────────────────────────────────
echo "[1/4] Installing NVIDIA driver and CUDA toolkit..."

apt-get update -y
apt-get install -y ubuntu-drivers-common

# CUDA 12.4 keyring for Ubuntu 22.04
wget -q https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/cuda-keyring_1.1-1_all.deb
dpkg -i cuda-keyring_1.1-1_all.deb
rm -f cuda-keyring_1.1-1_all.deb

apt-get update -y
apt-get install -y cuda-toolkit-12-4

# NVIDIA driver (non-interactive)
apt-get install -y nvidia-driver-550

echo "[1/4] NVIDIA + CUDA installation complete."

# ─── 2. LibreOffice ──────────────────────────────────────────────────────
echo "[2/4] Installing LibreOffice..."

apt-get install -y \
  libreoffice-core \
  libreoffice-writer \
  libreoffice-impress \
  libreoffice-calc

echo "[2/4] LibreOffice installation complete."

# ─── 3. poppler-utils (pdf2image 의존성) ────────────────────────────────
echo "[3/4] Installing poppler-utils..."

apt-get install -y poppler-utils

echo "[3/4] poppler-utils installation complete."

# ─── 4. 한글 폰트 ────────────────────────────────────────────────────────
echo "[4/4] Installing Nanum Korean fonts..."

apt-get install -y \
  fonts-nanum \
  fonts-nanum-coding \
  fonts-nanum-extra

fc-cache -fv

echo "[4/4] Fonts installation complete."

# ─── 완료 ────────────────────────────────────────────────────────────────
echo ""
echo "=========================================="
echo "  Setup complete!"
echo "  ⚠️  REBOOT REQUIRED to activate NVIDIA driver."
echo "  Run: sudo reboot"
echo "  After reboot, verify with: nvidia-smi"
echo "=========================================="
