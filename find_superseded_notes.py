#!/usr/bin/env python3
"""
find_superseded_notes.py – Identify potentially outdated notes based on dates, content overlap, and word count.
Now includes content similarity check to avoid false positives.
"""

import sys
import re
import csv
from pathlib import Path
from datetime import datetime
from collections import defaultdict

# Add the parent directory to sys.path so we can import Brain OS modules
sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, parse_frontmatter
except ImportError as e:
    print(f"❌ Error importing Brain OS modules: {e}")
    print("   Make sure config.py and vault_utils.py are in the same folder.")
    sys.exit(1)

VAULT_PATH = VAULT_CONFIG.vault_path

# ============================================================
# CONFIGURATION
# ============================================================
CONTENT_OVERLAP_THRESHOLD = 0.30  # Minimum overlap ratio (0.0 to 1.0)

# ============================================================
# HELPERS
# ============================================================

def extract_date(frontmatter: dict) -> datetime | None:
    """Extract date from source_date or last_updated."""
    for key in ['source_date', 'last_updated']:
        if key in frontmatter and frontmatter[key]:
            try:
                return datetime.strptime(frontmatter[key], '%Y-%m-%d')
            except:
                pass
    return None

def get_topic_tags(frontmatter: dict) -> set:
    """Extract topic tags (exclude domain tags like #domain/doing)."""
    tags = frontmatter.get('tags', [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(',')]
    return {t for t in tags if not t.startswith('#domain/') and not t.startswith('#core') and t != 'todo'}

def get_word_count(body: str) -> int:
    return len(body.split())

def token_set(text: str) -> set:
    """Return set of unique words (>=4 chars) from text."""
    return set(re.findall(r'\b[a-zA-Z]{4,}\b', text.lower()))

def content_overlap(body1: str, body2: str, threshold: float = CONTENT_OVERLAP_THRESHOLD) -> tuple[bool, float]:
    """
    Return (is_similar, overlap_ratio) where overlap_ratio is the Jaccard similarity
    of the token sets of the two bodies.
    """
    set1 = token_set(body1)
    set2 = token_set(body2)
    if not set1 or not set2:
        return False, 0.0
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    ratio = intersection / union if union > 0 else 0.0
    return ratio >= threshold, ratio

# ============================================================
# MAIN
# ============================================================

def main():
    print("🔍 Scanning for potentially superseded notes (content-aware)...")
    
    # Collect all notes with dates
    notes = []
    for md_file in VAULT_PATH.glob("*.md"):
        if md_file.parent != VAULT_PATH:
            continue
        try:
            content, _ = read_file_safe(md_file)
            fm, body = parse_frontmatter(content)
            date = extract_date(fm)
            if date:
                notes.append({
                    'filename': md_file.name,
                    'stem': md_file.stem,
                    'date': date,
                    'tags': get_topic_tags(fm),
                    'word_count': get_word_count(body),
                    'title': fm.get('title', md_file.stem),
                    'body': body
                })
        except Exception as e:
            print(f"⚠️ Could not read {md_file.name}: {e}")
            continue
    
    if not notes:
        print("⚠️ No notes with dates found.")
        return
    
    # Group by topic (shared tags)
    groups = defaultdict(list)
    for note in notes:
        for tag in note['tags']:
            groups[tag].append(note)
    
    # Find superseding pairs with content overlap check
    superseded = []
    for tag, group in groups.items():
        if len(group) < 2:
            continue
        # Sort by date (oldest first)
        sorted_group = sorted(group, key=lambda x: x['date'])
        for i in range(len(sorted_group)):
            for j in range(i+1, len(sorted_group)):
                older = sorted_group[i]
                newer = sorted_group[j]
                # Only consider if newer has more words (likely more detailed)
                if newer['word_count'] > older['word_count']:
                    # Content overlap check
                    is_similar, overlap_ratio = content_overlap(older['body'], newer['body'])
                    if is_similar:
                        superseded.append({
                            'older': older['filename'],
                            'newer': newer['filename'],
                            'topic': tag,
                            'older_date': older['date'].strftime('%Y-%m-%d'),
                            'newer_date': newer['date'].strftime('%Y-%m-%d'),
                            'older_words': older['word_count'],
                            'newer_words': newer['word_count'],
                            'overlap_ratio': round(overlap_ratio, 2)
                        })
    
    if not superseded:
        print("✅ No superseding pairs found after content filtering.")
        return
    
    print(f"\n📊 Found {len(superseded)} potential superseding pairs (content-filtered):\n")
    for pair in superseded:
        print(f"   {pair['older']} ({pair['older_date']}, {pair['older_words']} words)")
        print(f"   → {pair['newer']} ({pair['newer_date']}, {pair['newer_words']} words)")
        print(f"   Topic: {pair['topic']} | Overlap: {pair['overlap_ratio']:.2f}\n")
    
    # Save to CSV
    output_csv = VAULT_PATH / "00_CORE" / "superseded_pairs.csv"
    with open(output_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=superseded[0].keys())
        writer.writeheader()
        writer.writerows(superseded)
    print(f"✅ Report saved to: {output_csv}")

if __name__ == "__main__":
    main()