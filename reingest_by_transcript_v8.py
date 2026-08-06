#!/usr/bin/env python3
"""
reingest_by_transcript_v8.py - Typed‑Edge & Link‑Rich Edition
Location: C:/Users/ToddK/Documents/Developer/brain-scripts/reingest_by_transcript_v8.py

Scans the transient transcripts folder, processes raw text via Gemini,
and produces atomic Markdown notes with full typed edges and internal links.
Aligns with YT_Ingestor_v6 standard.
"""

import os
import sys
import re
import json
import argparse
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime

# --- Import Centralized Configuration ---
try:
    from config import VAULT_CONFIG
    VAULT_ROOT = Path(VAULT_CONFIG.vault_path)
    DEFAULT_TRANSCRIPT_DIR = Path(r"C:\Users\ToddK\Documents\Developer\transcripts")
except ImportError:
    VAULT_ROOT = Path(r"C:\Users\ToddK\Documents\Brain")
    DEFAULT_TRANSCRIPT_DIR = Path(r"C:\Users\ToddK\Documents\Developer\transcripts")

# Excluded folders (for safety – not used in this script, but kept for consistency)
EXCLUDED_FOLDERS = {"00_CORE", "Templates", "Personal", "Google AI Studio", ".obsidian", ".git", ".trash", "scripts"}

# Manifest file to track processed transcripts
MANIFEST_FILE = Path(__file__).parent / "processed_transcripts.txt"

# ============================================================
# SYSTEM PROMPT – YT_Ingestor_v6 (Typed‑Edge Edition)
# ============================================================
SYSTEM_PROMPT = f"""
You are a knowledge extraction expert. Your task is to process video transcripts and generate atomic notes following the YT_Ingestor_v6 protocol.

### INSTRUCTIONS:
1. Extract source metadata (type, title, video URL if available, channel name if known).
2. Deconstruct key insights into atomic notes. Each note captures ONE core concept or ONE actionable SOP.
3. Grounding Rule (CRITICAL): Only extract facts, steps, and concepts explicitly stated in the provided content. Do not add external assumptions or extrapolations.
4. Flat Vault Compliance (CRITICAL):
   - This vault is completely flat. All notes live in the root folder.
   - The `folder:` field MUST be set to `root`. Do NOT use subfolder names.
5. File Naming: Name each note using the `A - [Topic].md` prefix.
6. Typed Edges (NEW): Populate the `supports`, `depends_on`, `contradicts`, and `derived_from` fields with appropriate [[NoteName]] links that exist or are plausible. If none, leave empty arrays.
7. Internal Links (NEW): At the end of the note body, include a `## Related Notes` section with at least 3 relevant internal links ([[NoteName]]) to other notes that this content relates to. If you don't know exact filenames, use descriptive names as placeholders.

### OUTPUT FORMAT:
Output each atomic note as a separate Markdown file block starting with `### File: A - [Topic].md`.

YAML Frontmatter Schema:
---
type: playbook OR knowledge_asset
title: "Descriptive Title"
description: "1-2 sentence summary of the core insight or SOP."
tags:
  - #domain/doing (MANDATORY for playbooks) OR #domain/thinking (MANDATORY for knowledge assets)
  - #topic-tag
status: active
folder: root
last_updated: {datetime.now().strftime('%Y-%m-%d')}
source_video: "URL if known, else None"
source_channel: "Channel Name if known"
confidence: high OR medium OR low (# brief justification)
supports: []          # [[Related Note]]
depends_on: []
contradicts: []
derived_from: []
related_concepts:
  - [[Concept Name]]
---

Body Formatting Rules:
- Playbooks (type: playbook): Include a step-by-step checklist (- [ ]), code blocks, and an IF/THEN decision matrix or configuration table.
- Knowledge Assets (type: knowledge_asset): Focus on architecture, benchmarks, or conceptual comparisons formatted as structured Markdown (tables, diagrams, bullet points).
- Include a "### Source" section at the very bottom citing the title, channel, and any source info.
- IMPORTANT: End every note with a `## Related Notes` section containing at least 3 wikilinks (e.g., [[Concept A]], [[Tool B]], [[Methodology C]]). Use plausible note names; they will be linked later.
"""

# ============================================================
# HELPERS
# ============================================================
def load_manifest() -> set:
    """Load processed transcript filenames from manifest."""
    if not MANIFEST_FILE.exists():
        return set()
    with open(MANIFEST_FILE, 'r', encoding='utf-8') as f:
        return {line.strip() for line in f if line.strip()}

def add_to_manifest(filename: str) -> None:
    """Add a processed transcript filename to manifest."""
    with open(MANIFEST_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{filename}\n")
    print(f"   📝 Added to manifest: {filename}")

# ============================================================
# GEMINI REST API HELPERS
# ============================================================
def discover_active_model(api_key: str) -> str:
    """Dynamically query Google AI Studio for the best available model."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=10) as response:
            if response.status == 200:
                data = json.loads(response.read().decode('utf-8'))
                models = data.get("models", [])
                model_names = [m.get("name", "").replace("models/", "") for m in models]
                for preferred in ["gemini-3.6-flash", "gemini-3.6-thinking", "gemini-2.5-flash", "gemini-1.5-flash"]:
                    if preferred in model_names:
                        return preferred
                for name in model_names:
                    if "gemini" in name:
                        return name
    except Exception:
        pass
    return "gemini-1.5-flash"

def call_gemini_rest(prompt: str, system_instruction: str = None, api_key: str = None) -> str:
    """Direct REST call to Google Gemini API."""
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise ValueError("GEMINI_API_KEY environment variable is not set.")

    model = discover_active_model(key)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 4096
        }
    }

    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            if response.status == 200:
                res_body = json.loads(response.read().decode('utf-8'))
                try:
                    return res_body["candidates"][0]["content"]["parts"][0]["text"]
                except (KeyError, IndexError) as e:
                    raise RuntimeError(f"Unexpected API response structure: {res_body}") from e
            else:
                raise RuntimeError(f"API Error HTTP {response.status}: {response.read().decode('utf-8')}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP Error {e.code}: {e.read().decode('utf-8')}") from e

# ============================================================
# MAIN PROCESSING
# ============================================================
def process_transcript(transcript_text: str, filename: str, api_key: str = None) -> str:
    """Transform raw transcript into a markdown note using Gemini."""
    user_prompt = f"Source Filename: {filename}\n\nTranscript Content:\n{transcript_text}"
    return call_gemini_rest(
        prompt=user_prompt,
        system_instruction=SYSTEM_PROMPT,
        api_key=api_key
    )

def run_sweep(vault_dir: Path, transcript_dir: Path, overwrite: bool = False,
              keep_transcripts: bool = False, dry_run: bool = False):
    print("=" * 80)
    print("  Pristine REST Manual Transcript Ingestor (v8 Typed‑Edge Edition)")
    print("  Generates notes with full typed edges and internal links.")
    print("=" * 80)

    if not vault_dir.exists():
        print(f"❌ [ERROR] Vault root directory does not exist: {vault_dir}")
        sys.exit(1)

    if not transcript_dir.exists():
        print(f"❌ [ERROR] Transcript intake directory does not exist: {transcript_dir}")
        print(f"   Please place raw .txt transcripts inside: {transcript_dir}")
        sys.exit(1)

    transcripts = list(transcript_dir.glob("*.txt"))
    if not transcripts:
        print(f"⚠️ No .txt transcript files found in: {transcript_dir}")
        return

    # Load manifest to skip already processed
    manifest = load_manifest()
    to_process = [t for t in transcripts if t.name not in manifest]
    skipped = len(transcripts) - len(to_process)

    if skipped > 0:
        print(f"⏭️ Skipping {skipped} already processed transcript(s) (from manifest).")

    if not to_process:
        print("✅ All transcripts have already been processed. Nothing to do.")
        return

    print(f"📂 Scanning transcripts folder: {transcript_dir}")
    print(f"🎯 Target Flat Vault Root:    {vault_dir}")
    print(f"📦 New transcripts to process: {len(to_process)}\n")

    api_key = os.getenv("GEMINI_API_KEY")
    if not dry_run and not api_key:
        print("❌ [ERROR] GEMINI_API_KEY environment variable is not defined.")
        sys.exit(1)

    success_count = 0
    failure_count = 0
    deleted_count = 0

    for t_path in to_process:
        print(f"🔄 Processing transcript: {t_path.name}...")
        try:
            raw_text = t_path.read_text(encoding="utf-8", errors="ignore")
            if not raw_text.strip():
                print(f"⚠️ [SKIP] Transcript file is empty: {t_path.name}")
                continue

            if dry_run:
                print(f"   [DRY-RUN] Would synthesize '{t_path.name}' into vault root.")
                success_count += 1
                continue

            # Generate markdown note via Gemini
            synthesized_md = process_transcript(raw_text, t_path.stem, api_key=api_key)

            # Extract the filename from the generated markdown (it should start with "### File: ...")
            filename_match = re.search(r"###\s*File:\s*(.*?)(?:\n|$)", synthesized_md)
            if filename_match:
                raw_filename = filename_match.group(1).strip()
                safe_name = re.sub(r'[\\/*?:"<>|]', '', raw_filename)
            else:
                # Fallback: use stem with "A - " prefix if not already
                base = re.sub(r'[^a-zA-Z0-9_\- ]', '', t_path.stem).strip()
                if not base.startswith("A - "):
                    base = f"A - {base}"
                safe_name = base

            if not safe_name.endswith(".md"):
                safe_name += ".md"

            output_path = vault_dir / safe_name

            if output_path.exists() and not overwrite:
                print(f"⚠️ [CONFLICT] Output file already exists: {safe_name}. Use --overwrite to replace.")
                failure_count += 1
                continue

            output_path.write_text(synthesized_md, encoding="utf-8")
            print(f"   [SAVED] Created atomic note: {safe_name}")
            success_count += 1

            # Add to manifest
            add_to_manifest(t_path.name)

            if not keep_transcripts:
                t_path.unlink()
                print(f"   [CLEANUP] Deleted raw transcript: {t_path.name}")
                deleted_count += 1

        except Exception as e:
            print(f"❌ [ERROR] Failed processing {t_path.name}: {e}")
            failure_count += 1

    print("\n" + "=" * 80)
    print(f"[*] Ingestion run complete.")
    print(f"    Success: {success_count} | Failures: {failure_count} | Cleaned Transcripts: {deleted_count}")
    print("=" * 80)

# ============================================================
# COMMAND LINE ENTRY
# ============================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Manual Transcript Ingestor v8 (Typed‑Edge Edition)")
    parser.add_argument("--vault", default=str(VAULT_ROOT), help="Absolute path to your flat Obsidian Vault root")
    parser.add_argument("--transcript-dir", default=str(DEFAULT_TRANSCRIPT_DIR), help="Folder containing raw transcript .txt files")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite output file if it already exists in vault root")
    parser.add_argument("--keep-transcripts", action="store_true", help="Do not delete raw transcript .txt files after successful ingestion")
    parser.add_argument("--dry-run", action="store_true", help="Simulate execution without calling Gemini API or writing files")

    args = parser.parse_args()
    run_sweep(
        vault_dir=Path(args.vault),
        transcript_dir=Path(args.transcript_dir),
        overwrite=args.overwrite,
        keep_transcripts=args.keep_transcripts,
        dry_run=args.dry_run
    )