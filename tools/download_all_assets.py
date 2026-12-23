#!/usr/bin/env python3
"""
Unified Asset Downloader for Triton Spark TTS + RVC

Downloads:
1. Spark-TTS-0.5B model from HuggingFace
2. RVC base models (HuBERT, RMVPE)
3. RVC pretrained models (optional)

Usage:
    python tools/download_all_assets.py [--spark-only] [--rvc-only] [--skip-pretrained]

Environment:
    SPARK_MODEL_DIR: Where to save Spark model (default: ./pretrained_models/Spark-TTS-0.5B)
    ASSETS_DIR: Directory for RVC assets (default: ./assets)
"""

import os
import sys
import argparse
import hashlib
import subprocess
from pathlib import Path
from typing import Optional

import requests


# =============================================================================
# Configuration
# =============================================================================

# HuggingFace model for Spark TTS
SPARK_HF_REPO = "SparkAudio/Spark-TTS-0.5B"
SPARK_HF_REVISION = "642071559bfc6346c2359d19dcb6be3f9dd8a05d"

# RVC model download URLs
RVC_DOWNLOAD_LINK = "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/e6d0c1a17da07c33557852f9dfa2bd44cc75737d/"

# Required RVC models and their SHA-256. Loading a .pt file can run code inside it, so only these exact files are used.
RVC_REQUIRED_MODELS = {
    "hubert": {
        "hubert_base.pt": "f54b40fd2802423a5643779c4861af1e9ee9c1564dc9d32f54f20b5ffba7db96",
    },
    "rmvpe": {
        "rmvpe.pt": "6d62215f4306e3ca278246188607209f09af3dc77ed4232efdd069798c4ec193",
        "rmvpe.onnx": "5370e71ac80af8b4b7c793d27efd51fd8bf962de3a7ede0766dac0befa3660fd",
    },
}



# =============================================================================
# Utility Functions
# =============================================================================

def matches_sha256(path: Path, expected: str) -> bool:
    """Whether a file is exactly the one expected."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() == expected.lower():
        return True
    print(f"\n  [ERROR] {path.name} is not the expected file: its SHA-256 is {digest.hexdigest()}")
    return False


def download_file(url: str, dest_path: Path, sha256: str, desc: str = None) -> bool:
    """Download a file with progress indication, and keep it only if its hash matches."""
    if dest_path.exists() and matches_sha256(dest_path, sha256):
        print(f"  [SKIP] {dest_path.name} already exists")
        return True

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"  [DOWNLOAD] {desc or dest_path.name}...")

    try:
        with requests.get(url, stream=True) as r:
            r.raise_for_status()
            total = int(r.headers.get('content-length', 0))
            downloaded = 0

            with open(dest_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total:
                        pct = downloaded * 100 // total
                        print(f"\r  [DOWNLOAD] {desc or dest_path.name}... {pct}%", end="")

        if not matches_sha256(dest_path, sha256):
            dest_path.unlink()
            return False
        print(f"\r  [DONE] {dest_path.name}" + " " * 20)
        return True

    except Exception as e:
        print(f"\n  [ERROR] Failed to download {url}: {e}")
        if dest_path.exists():
            dest_path.unlink()
        return False


def run_command(command: list, error_msg: str) -> bool:
    """Run a shell command."""
    try:
        subprocess.run(command, check=True)
        return True
    except subprocess.CalledProcessError:
        print(f"  [ERROR] {error_msg}")
        return False


# =============================================================================
# Spark TTS Download
# =============================================================================

def download_spark_model(model_dir: Path) -> bool:
    """Download Spark-TTS-0.5B from HuggingFace."""
    print("\n" + "=" * 60)
    print("Downloading Spark-TTS-0.5B Model")
    print("=" * 60)

    if (model_dir / "config.yaml").exists():
        print(f"  [SKIP] Model already exists at {model_dir}")
        return True

    model_dir.mkdir(parents=True, exist_ok=True)

    # Try huggingface-cli first
    try:
        print("  [INFO] Using huggingface-cli...")
        result = subprocess.run(
            ["huggingface-cli", "download", SPARK_HF_REPO, "--revision", SPARK_HF_REVISION, "--local-dir", str(model_dir)],
            check=True
        )
        print("  [DONE] Spark-TTS-0.5B downloaded successfully")
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass

    # Fallback to huggingface_hub Python API
    try:
        print("  [INFO] Using huggingface_hub Python API...")
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id=SPARK_HF_REPO, revision=SPARK_HF_REVISION, local_dir=str(model_dir))
        print("  [DONE] Spark-TTS-0.5B downloaded successfully")
        return True
    except Exception as e:
        print(f"  [ERROR] Failed to download Spark model: {e}")
        return False


# =============================================================================
# RVC Assets Download
# =============================================================================

def download_rvc_assets(assets_dir: Path) -> bool:
    """Download RVC required assets (HuBERT, RMVPE)."""
    print("\n" + "=" * 60)
    print("Downloading RVC Assets")
    print("=" * 60)

    success = True

    # Download required models
    for subdir, models in RVC_REQUIRED_MODELS.items():
        dest_dir = assets_dir / subdir
        for model, sha256 in models.items():
            url = f"{RVC_DOWNLOAD_LINK}{model}"
            if not download_file(url, dest_dir / model, sha256, f"{subdir}/{model}"):
                success = False

    if success:
        print("  [DONE] RVC assets downloaded successfully")
    return success


# =============================================================================
# RVC Voice Model Download
# =============================================================================

def download_rvc_voice_model(url: str, assets_dir: Path, logs_dir: Path, sha256: str = None) -> bool:
    """
    Download and extract an RVC voice model from a zip URL.

    Args:
        url: URL to the zip file (e.g., HuggingFace)
        assets_dir: Directory for RVC assets (contains weights/)
        logs_dir: Directory for logs and index files
        sha256: The zip's expected SHA-256; any other file is refused
    """
    import tempfile
    import zipfile
    import shutil
    import re

    print("\n" + "=" * 60)
    print(f"Downloading RVC Voice Model")
    print("=" * 60)

    # Extract clean filename from URL (handle ?download=true etc.)
    url_path = url.split("?")[0]  # Remove query params
    zip_filename = Path(url_path).name
    if not zip_filename.endswith(".zip"):
        zip_filename = "model.zip"

    weights_dir = assets_dir / "weights"

    weights_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    # Use a fixed temp path so we can detect incomplete downloads
    tmp_path = Path(tempfile.gettempdir()) / f"rvc_download_{zip_filename}"

    # Always re-download to temp (don't trust cached files)
    # The check for existing files happens after extraction
    if tmp_path.exists():
        print(f"  [CLEAN] Removing previous temp file...")
        tmp_path.unlink()

    print(f"  [DOWNLOAD] {zip_filename}...")
    try:
        # Follow redirects and download
        with requests.get(url, stream=True, allow_redirects=True) as r:
            r.raise_for_status()
            total = int(r.headers.get('content-length', 0))
            downloaded = 0

            with open(tmp_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total:
                        pct = downloaded * 100 // total
                        print(f"\r  [DOWNLOAD] {zip_filename}... {pct}%", end="")

            print(f"\r  [DONE] Downloaded {zip_filename}" + " " * 20)

    except Exception as e:
        print(f"\n  [ERROR] Failed to download {url}: {e}")
        if tmp_path.exists():
            tmp_path.unlink()
        return False

    if sha256:
        if not matches_sha256(tmp_path, sha256):
            tmp_path.unlink()
            return False
    else:
        print("  [WARN] No --rvc-model-sha256 given: a voice model can run code when loaded, so use one you trust")

    # Verify it's a valid zip before extraction
    if not zipfile.is_zipfile(tmp_path):
        print(f"  [ERROR] Downloaded file is not a valid zip archive")
        print(f"  [INFO] File size: {tmp_path.stat().st_size} bytes")
        # Check if it's HTML (common redirect issue)
        with open(tmp_path, 'rb') as f:
            header = f.read(100)
            if b'<!DOCTYPE' in header or b'<html' in header.lower():
                print(f"  [ERROR] Received HTML instead of zip - URL may require authentication")
        tmp_path.unlink()
        return False

    # Extract
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            print(f"  [EXTRACT] Extracting {zip_filename}...")

            with zipfile.ZipFile(tmp_path, 'r') as zip_ref:
                zip_ref.extractall(tmpdir)

            # Move files to correct locations
            pth_files = list(tmpdir.rglob("*.pth"))
            index_files = list(tmpdir.rglob("*.index"))

            if not pth_files:
                print(f"  [WARN] No .pth files found in archive")

            for f in pth_files:
                dest = weights_dir / f.name
                print(f"  [MOVE] {f.name} -> assets/weights/")
                shutil.move(str(f), str(dest))

            for f in index_files:
                dest = logs_dir / f.name
                print(f"  [MOVE] {f.name} -> logs/")
                shutil.move(str(f), str(dest))

        print("  [DONE] Voice model extracted successfully")
        return True

    except zipfile.BadZipFile as e:
        print(f"  [ERROR] Corrupt zip file: {e}")
        return False

    except Exception as e:
        print(f"  [ERROR] Failed to extract: {e}")
        return False

    finally:
        if tmp_path.exists():
            tmp_path.unlink()


# =============================================================================
# Main
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Download Spark TTS and RVC assets"
    )
    parser.add_argument(
        "--spark-only", action="store_true",
        help="Only download Spark TTS model"
    )
    parser.add_argument(
        "--rvc-only", action="store_true",
        help="Only download RVC assets"
    )
    parser.add_argument(
        "--rvc-model", type=str,
        help="URL to RVC voice model zip to download"
    )
    parser.add_argument(
        "--rvc-model-sha256", type=str,
        help="Expected SHA-256 of that zip; any other file is refused"
    )
    parser.add_argument(
        "--spark-dir", type=str,
        default=os.environ.get("SPARK_MODEL_DIR", "./pretrained_models/Spark-TTS-0.5B"),
        help="Directory for Spark model"
    )
    parser.add_argument(
        "--assets-dir", type=str,
        default=os.environ.get("ASSETS_DIR", "./assets"),
        help="Directory for RVC assets"
    )
    parser.add_argument(
        "--logs-dir", type=str,
        default=os.environ.get("LOGS_DIR", "./logs"),
        help="Directory for logs and index files"
    )

    args = parser.parse_args()

    spark_dir = Path(args.spark_dir)
    assets_dir = Path(args.assets_dir)
    logs_dir = Path(args.logs_dir)

    print("=" * 60)
    print("Triton Spark TTS + RVC Asset Downloader")
    print("=" * 60)
    print(f"Spark model dir: {spark_dir}")
    print(f"Assets dir:      {assets_dir}")
    print(f"Logs dir:        {logs_dir}")

    success = True

    # Download Spark model
    if not args.rvc_only:
        if not download_spark_model(spark_dir):
            success = False

    # Download RVC assets
    if not args.spark_only:
        if not download_rvc_assets(assets_dir):
            success = False

    # Download specific RVC voice model if provided
    if args.rvc_model:
        if not download_rvc_voice_model(args.rvc_model, assets_dir, logs_dir, args.rvc_model_sha256):
            success = False

    print("\n" + "=" * 60)
    if success:
        print("All downloads completed successfully!")
    else:
        print("Some downloads failed. Check errors above.")
        sys.exit(1)
    print("=" * 60)


if __name__ == "__main__":
    main()
