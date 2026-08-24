"""Centralized configuration for Alpha Agents backend."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


# Gemini API (OpenAI-compatible endpoint)
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_BASE_URL: str = os.getenv(
    "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
)
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
GEMINI_TIMEOUT: int = int(os.getenv("GEMINI_TIMEOUT", "60"))

# Data paths (relative to project root)
PARQUET_GLOB: str = str(
    PROJECT_ROOT / "data" / "clean" / "year=*" / "month=*" / "*.parquet"
)
SYMBOLS_CSV: str = str(PROJECT_ROOT / "metadata" / "symbols.csv")
