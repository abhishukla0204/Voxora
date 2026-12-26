"""Deepgram Nova-3 WER & ML-keyterm recall benchmark (offline scorer + live mode).

Score pre-recorded audio clips with vs. without Voxora's ML keyterm list to
quantify recognition gains on domain jargon (LoRA, RLHF, FAISS, ONNX, vLLM, etc.).

Manifest JSONL format (evals/fixtures/audio/manifest.jsonl):
    {"audio": "clip1.wav", "reference": "I fine-tuned Llama with QLoRA and evaluated on FAISS HNSW.", "terms": ["QLoRA", "FAISS", "HNSW"]}

Usage (from agent/):
    uv run python evals/wer_eval.py --manifest evals/fixtures/audio/manifest.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import aiohttp
from dotenv import load_dotenv

AGENT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AGENT_DIR))

from prompts import DEFAULT_ML_KEYTERMS  # noqa: E402


def normalize_words(text: str) -> list[str]:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return cleaned.split()


def compute_wer(reference: str, hypothesis: str) -> float:
    """Standard word-level Levenshtein error rate (0.0 = exact match)."""
    ref = normalize_words(reference)
    hyp = normalize_words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0

    dp = list(range(len(hyp) + 1))
    for i, r_word in enumerate(ref, start=1):
        prev = dp[0]
        dp[0] = i
        for j, h_word in enumerate(hyp, start=1):
            cur = dp[j]
            cost = 0 if r_word == h_word else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return round(dp[-1] / len(ref), 4)


def compute_keyword_recall(reference_terms: list[str], hypothesis: str) -> float:
    """Fraction of expected domain terms present in the normalized hypothesis."""
    if not reference_terms:
        return 1.0
    hyp_norm = " ".join(normalize_words(hypothesis))
    hits = 0
    for term in reference_terms:
        term_norm = " ".join(normalize_words(term))
        if term_norm and term_norm in hyp_norm:
            hits += 1
    return round(hits / len(reference_terms), 4)


async def _transcribe_deepgram(
    session: aiohttp.ClientSession,
    audio_path: Path,
    api_key: str,
    model: str,
    keyterms: list[str] | None,
) -> str:
    params: list[tuple[str, str]] = [("model", model), ("language", "en-US"), ("punctuate", "true")]
    if keyterms:
        params.extend(("keyterm", term) for term in keyterms)

    content_type = "audio/wav"
    if audio_path.suffix.lower() == ".mp3":
        content_type = "audio/mpeg"
    elif audio_path.suffix.lower() == ".webm":
        content_type = "audio/webm"

    async with session.post(
        "https://api.deepgram.com/v1/listen",
        params=params,
        headers={"Authorization": f"Token {api_key}", "Content-Type": content_type},
        data=audio_path.read_bytes(),
    ) as resp:
        resp.raise_for_status()
        payload = await resp.json()
    channels = payload.get("results", {}).get("channels") or []
    if not channels:
        return ""
    alts = channels[0].get("alternatives") or []
    return alts[0].get("transcript", "") if alts else ""


async def run_live_wer(manifest_path: Path, model: str) -> None:
    load_dotenv(AGENT_DIR / ".env.local")
    load_dotenv(AGENT_DIR / ".env")
    api_key = os.getenv("DEEPGRAM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("DEEPGRAM_API_KEY is required for live WER evaluation.")

    rows = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    base_dir = manifest_path.parent
    results: list[dict[str, Any]] = []

    async with aiohttp.ClientSession() as http:
        for row in rows:
            audio = base_dir / row["audio"]
            ref = row["reference"]
            terms = row.get("terms") or []
            hyp_plain = await _transcribe_deepgram(http, audio, api_key, model, None)
            hyp_boost = await _transcribe_deepgram(http, audio, api_key, model, DEFAULT_ML_KEYTERMS)
            results.append(
                {
                    "audio": row["audio"],
                    "wer_plain": compute_wer(ref, hyp_plain),
                    "wer_keyterm": compute_wer(ref, hyp_boost),
                    "recall_plain": compute_keyword_recall(terms, hyp_plain),
                    "recall_keyterm": compute_keyword_recall(terms, hyp_boost),
                }
            )

    print("| Clip | WER (plain) | WER (+keyterms) | Term Recall (plain) | Term Recall (+keyterms) |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for r in results:
        print(
            f"| `{r['audio']}` | {r['wer_plain']:.3f} | **{r['wer_keyterm']:.3f}** "
            f"| {r['recall_plain']*100:.0f}% | **{r['recall_keyterm']*100:.0f}%** |"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Deepgram WER with vs. without ML keyterms.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model", default="nova-3")
    args = parser.parse_args()
    asyncio.run(run_live_wer(args.manifest, args.model))


if __name__ == "__main__":
    main()
