#!/usr/bin/env python3
"""
ingest_urls.py (v23 – Jina Reader Edition)
Location: C:/Users/ToddK/Documents/Developer/brain-scripts/ingest_urls.py

Batch Ingestion Script for YouTube URLs and general webpages.
- YouTube: fetches transcript via Apify (seemuapps/youtube-transcript-scraper).
- Webpages: extracts content via Jina Reader (free, handles dynamic pages).
- Sends content to GeminiClient for atomic note generation.
- Writes notes to vault root (no "A - " prefix).
- Updates Index.md and graph_map.md.
- Tracks processed URLs in a manifest to prevent duplicates.
"""

import os
import re
import sys
import time
import asyncio
from pathlib import Path
from datetime import datetime

# For HTTP requests to Jina Reader and Apify
import aiohttp

# Apify client
from apify_client import ApifyClientAsync

sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import write_file_safe
    from gemini_client import GeminiClient
    import index_updater_v2
    import graph_updater_v2
except ImportError as e:
    print(f"❌ Error importing Brain OS modules: {e}")
    sys.exit(1)

VAULT_PATH = VAULT_CONFIG.vault_path
URLS_FILE = Path(__file__).parent / "urls.txt"
COOKIES_FILE = Path(__file__).parent / "youtube_cookies.txt"
MANIFEST_FILE = Path(__file__).parent / "processed_urls.txt"

# Read API tokens from environment
APIFY_TOKEN = os.getenv("APIFY_TOKEN")
if not APIFY_TOKEN:
    print("❌ APIFY_TOKEN environment variable not set. YouTube processing will fail.")
    sys.exit(1)

# ============================================================
# CONFIGURATION
# ============================================================
DELAY_SECONDS = 60          # pause between items
MAX_RETRIES = 3             # number of retries per video
RETRY_BACKOFF = 120         # seconds to wait before retrying

# ============================================================
# SYSTEM PROMPT – YT_Ingestor_v6 (No "A - " Prefix)
# ============================================================
SYSTEM_PROMPT = f"""
You are a knowledge extraction expert. Your task is to process content (either a YouTube transcript or a webpage) and generate atomic notes following the YT_Ingestor_v6 protocol.

### INSTRUCTIONS:
1. Extract source metadata (type, title, source URL, channel name if applicable).
2. Deconstruct key insights into atomic notes. Each note captures ONE core concept or ONE actionable SOP.
3. Grounding Rule (CRITICAL): Only extract facts, steps, and concepts explicitly stated in the provided content. Do not add external assumptions or extrapolations.
4. Flat Vault Compliance (CRITICAL):
   - This vault is completely flat. All notes live in the root folder.
   - The `folder:` field MUST be set to `root`. Do NOT use subfolder names.
5. File Naming: Name each note using a descriptive topic name (e.g., `[Topic].md`). Do NOT use the "A - " prefix.
6. Source URL: The source URL MUST be included in the `source_video:` or `source_document:` field. Use the exact URL provided.
7. Typed Edges: Populate the `supports`, `depends_on`, `contradicts`, and `derived_from` fields with appropriate [[NoteName]] links that exist or are plausible.
8. Internal Links: At the end of the note body, include a `## Related Notes` section with at least 3 relevant internal links.

### OUTPUT FORMAT:
Output each atomic note as a separate Markdown file block starting with `### File: [Topic].md`.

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
source_video: "URL"  # use this field for YouTube
source_document: "URL"  # use this for webpages
source_channel: "Channel Name"
confidence: high OR medium OR low (# brief justification)
supports: []
depends_on: []
contradicts: []
derived_from: []
related_concepts:
  - [[Concept Name]]
---

Body Formatting Rules:
- Playbooks (type: playbook): Include a step-by-step checklist (- [ ]), code blocks, and an IF/THEN decision matrix or configuration table.
- Knowledge Assets (type: knowledge_asset): Focus on architecture, benchmarks, or conceptual comparisons formatted as structured Markdown.
- Include a "### Source" section at the very bottom citing the title, channel, URL, and confidence justification.
- IMPORTANT: End every note with a `## Related Notes` section containing at least 3 wikilinks.
"""

# ============================================================
# HELPERS
# ============================================================

def extract_video_id(url: str) -> str:
    """Extract video ID from YouTube URL."""
    patterns = [
        r"(?:v=|\/)([0-9A-Za-z_-]{11})(?:[&?]|$)",
        r"youtu\.be\/([0-9A-Za-z_-]{11})",
        r"embed\/([0-9A-Za-z_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None

def is_youtube_url(url: str) -> bool:
    """Return True if the URL is a YouTube video link."""
    return extract_video_id(url) is not None

def parse_netscape_cookies(filepath: Path) -> dict:
    """Parse Netscape cookies.txt and return dict for .youtube.com."""
    cookies = {}
    if not filepath.exists():
        print(f"   ⚠️ Cookies file not found: {filepath}. Skipping cookies.")
        return cookies
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split('\t')
            if len(parts) >= 7:
                domain = parts[0]
                if '.youtube.com' in domain:
                    cookies[parts[5]] = parts[6]
    return cookies

def load_cookies() -> dict:
    return parse_netscape_cookies(COOKIES_FILE)

# ============================================================
# MANIFEST FUNCTIONS
# ============================================================
def load_manifest() -> set:
    if not MANIFEST_FILE.exists():
        return set()
    with open(MANIFEST_FILE, 'r', encoding='utf-8') as f:
        return {line.strip() for line in f if line.strip()}

def add_to_manifest(url: str) -> None:
    with open(MANIFEST_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{url}\n")
    print(f"   📝 Added to manifest: {url}")

# ============================================================
# YOUTUBE TRANSCRIPT FETCHING (Apify)
# ============================================================
async def fetch_transcript_apify(video_id: str) -> tuple[str, str]:
    client = ApifyClientAsync(token=APIFY_TOKEN)
    cookies = load_cookies()
    run_input = {
        "videoUrls": [f"https://www.youtube.com/watch?v={video_id}"],
        "language": "en",
        "proxyMode": "residential",
    }
    if cookies:
        run_input["cookies"] = cookies
        print("   🍪 Using cookies to authenticate...")
    try:
        print("   📤 Sending request to Apify...")
        actor_call = await client.actor("seemuapps/youtube-transcript-scraper").call(run_input=run_input)
        dataset_items = await client.dataset(actor_call.default_dataset_id).list_items()
        if not dataset_items.items:
            print(f"   ⚠️ No transcript returned for video {video_id}")
            return None, None
        item = dataset_items.items[0]
        if item.get("status") == "error":
            print(f"   ⚠️ Apify error: {item.get('error', 'unknown error')}")
            return None, None
        transcript_data = item.get("transcript")
        if not transcript_data:
            print("   ⚠️ Transcript empty")
            return None, None
        if isinstance(transcript_data, list):
            transcript = " ".join([seg.get("text", "") for seg in transcript_data])
        else:
            transcript = str(transcript_data)
        lang = item.get("language", "en")
        if not transcript.strip():
            print("   ⚠️ Transcript empty after processing")
            return None, None
        print(f"   ✅ Transcript fetched ({len(transcript)} chars)")
        return transcript, lang
    except Exception as e:
        print(f"   ❌ Apify call failed: {str(e)[:150]}")
        return None, None

def fetch_transcript_with_retry(video_id: str) -> tuple[str, str]:
    for attempt in range(1, MAX_RETRIES + 1):
        print(f"   🔄 Attempt {attempt}/{MAX_RETRIES}...")
        text, lang = asyncio.run(fetch_transcript_apify(video_id))
        if text is not None:
            return text, lang
        if attempt < MAX_RETRIES:
            wait = RETRY_BACKOFF * (2 ** (attempt - 1))
            print(f"   ⏳ Retrying in {wait} seconds...")
            time.sleep(wait)
    return None, None

# ============================================================
# WEBPAGE CONTENT EXTRACTION (Jina Reader – FREE)
# ============================================================
async def fetch_webpage_content_jina(url: str) -> tuple[str, str]:
    """
    Use Jina Reader to extract clean Markdown from any webpage.
    Handles dynamic content (JavaScript) – free tier: 10,000 requests/month.
    Returns (content_text, content_type) or (None, None).
    """
    jina_url = f"https://r.jina.ai/{url}"
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(jina_url) as response:
                if response.status != 200:
                    error_text = await response.text()
                    print(f"   ❌ Jina Reader error {response.status}: {error_text[:150]}")
                    return None, None
                content = await response.text()
                if content and len(content.strip()) > 100:
                    return content, "webpage"
                else:
                    print("   ⚠️ Jina Reader returned empty or very short content.")
                    return None, None
    except Exception as e:
        print(f"   ❌ Jina Reader request failed: {e}")
        return None, None

# ============================================================
# PROCESSING & SAVING
# ============================================================
def process_url(client: GeminiClient, url: str):
    """Process a single URL (YouTube or webpage) with retry."""
    if is_youtube_url(url):
        video_id = extract_video_id(url)
        if not video_id:
            print(f"   ⚠️ Invalid YouTube URL: {url}")
            return False
        
        print(f"\n🎥 Processing YouTube: {url}")
        print("   1. Fetching YouTube transcript via Apify...")
        transcript, language = fetch_transcript_with_retry(video_id)
        if not transcript:
            print(f"   ❌ Failed to fetch transcript after {MAX_RETRIES} attempts.")
            return False
        content = transcript
        content_type = "youtube"
        print(f"   ✓ Transcript fetched ({language})")
        
    else:
        print(f"\n🌐 Processing webpage: {url}")
        print("   1. Extracting webpage content via Jina Reader (free)...")
        content, content_type = asyncio.run(fetch_webpage_content_jina(url))
        if not content:
            print("   ❌ Failed to extract webpage content.")
            return False
        print(f"   ✓ Content extracted ({len(content)} chars)")

    print("   2. Sending content to Gemini API...")
    # Adjust the source field in prompt based on content type
    if content_type == "youtube":
        source_field = "source_video"
        source_value = url
    else:
        source_field = "source_document"
        source_value = url

    prompt = f"{SYSTEM_PROMPT}\n\nSource URL: {url}\nContent type: {content_type}\n\nContent:\n{content}"

    try:
        response_text = client.generate_content(prompt)
    except Exception as e:
        print(f"   ❌ Gemini API call failed: {e}")
        return False

    print("   3. Parsing atomic notes and saving to vault root...")
    blocks = re.split(r"###\s*File:\s*", response_text)
    saved_count = 0

    for block in blocks:
        if not block.strip():
            continue
        lines = block.strip().split("\n")
        raw_filename = lines[0].strip()
        filename = re.sub(r'[\\/*?:"<>|]', "", raw_filename)
        if not filename.endswith(".md"):
            filename += ".md"
        file_content = "\n".join(lines[1:]).strip()
        
        # Ensure the source URL is present (inject if missing)
        if "source_video:" not in file_content and "source_document:" not in file_content:
            file_content = re.sub(
                r'(type:.*?\n)(.*?)(\n---)',
                f'\\1{source_field}: "{url}"\\2\\3',
                file_content,
                flags=re.DOTALL
            )
        
        filepath = VAULT_PATH / filename
        write_file_safe(filepath, file_content)
        print(f"   ✅ Saved: {filepath.name}")
        saved_count += 1

    return saved_count > 0

# ============================================================
# MAIN
# ============================================================
def main():
    print("🚀 Initializing Batch Ingestion (Jina Reader Edition)...")
    if not URLS_FILE.exists():
        with open(URLS_FILE, "w", encoding="utf-8") as f:
            f.write("# Paste YouTube URLs or general webpages here (one per line)\n")
        print(f"✅ Created {URLS_FILE}. Please add your URLs and run again.")
        return

    with open(URLS_FILE, "r", encoding="utf-8") as f:
        all_urls = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]

    if not all_urls:
        print(f"⚠️ No URLs found in {URLS_FILE.name}. Add URLs and run again.")
        return

    manifest = load_manifest()
    urls_to_process = [url for url in all_urls if url not in manifest]
    skipped = len(all_urls) - len(urls_to_process)

    if skipped > 0:
        print(f"⏭️ Skipping {skipped} already processed URL(s) (from manifest).")

    if not urls_to_process:
        print("✅ All URLs have already been processed. Nothing to do.")
        return

    print(f"📂 Destination Vault: {VAULT_PATH}")
    print(f"📄 Found {len(urls_to_process)} new URL(s) to process")
    print("   - YouTube videos: using Apify transcript scraper")
    print("   - Other webpages: using Jina Reader (free, handles dynamic pages)")
    
    try:
        client = GeminiClient()
    except Exception as e:
        print(f"❌ Failed to initialize Gemini client: {e}")
        return

    success_count = 0
    failed_urls = []

    for idx, url in enumerate(urls_to_process, 1):
        print(f"\n[{idx}/{len(urls_to_process)}]")
        if process_url(client, url):
            success_count += 1
            add_to_manifest(url)
        else:
            failed_urls.append(url)

        if idx < len(urls_to_process):
            print(f"   ⏳ Rate-limit pause ({DELAY_SECONDS}s)...")
            time.sleep(DELAY_SECONDS)

    print("\n" + "=" * 50)
    print(f"📊 Batch Ingestion Complete:")
    print(f"   ✅ Successfully processed: {success_count}")
    print(f"   ❌ Failed/Skipped: {len(failed_urls)}")
    if failed_urls:
        print("   Failed URLs:")
        for url in failed_urls:
            print(f"      - {url}")
    print("=" * 50)

    if success_count > 0:
        print("\n🔄 Running Post-Ingestion Vault Maintenance...")
        try:
            print("   -> Updating Index.md...")
            index_updater_v2.main()
            print("   -> Updating graph_map.md...")
            graph_updater_v2.update_graph_map(dry_run=False)
            print("✅ System indexes fully updated!")
        except Exception as e:
            print(f"⚠️ Post-maintenance trigger failed: {e}")

if __name__ == "__main__":
    main()