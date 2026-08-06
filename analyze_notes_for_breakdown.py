#!/usr/bin/env python3
"""
analyze_notes_for_breakdown.py (v2 - Strict Playbook Classification)
Scans existing vault notes and uses Gemini to recommend:
- "playbook" (keep as a single step-by-step guide) – ONLY if explicit checklist/commands
- "split_atomic" (break into multiple atomic notes)
- "keep_atomic" (already atomic, keep as is)

Outputs a CSV report for manual review.
"""

import re
import csv
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, parse_frontmatter
    from gemini_client import GeminiClient
except ImportError as e:
    print(f"❌ Error importing modules: {e}")
    sys.exit(1)

VAULT_PATH = VAULT_CONFIG.vault_path

# Excluded system files (never analyze)
SYSTEM_FILES = {
    "Index.md", "Automated Ingestion Protocol.md", "data_schema.md",
    "graph_map.md", "maintenance_playbook.md", "system_instructions.md",
    "System_Persona_Parameters.md", "YT_Analysis.md", "YT_Ingestor_v5.md",
    "Vault_Manifest.md", "Production_Hub_Hardware_Profile.md",
    "Hardware Profile - Production Hub (HP EliteBook 840 G5).md",
    "Hardware Profile - Research Engine (Surface Pro X).md",
    "CDE_BrainOS_State_Recap.md", "BrainOS_Master_State_Recap.md",
    "YT_Ingestor_v6.md", "reingest_by_transcript_v7.md"
}

# Minimum word count to consider (short notes are probably atomic already)
MIN_WORDS = 200

def is_system_file(filename: str) -> bool:
    return filename in SYSTEM_FILES

def get_note_content(filepath: Path) -> tuple[str, dict, str]:
    result = read_file_safe(filepath)
    if isinstance(result, tuple):
        content, _ = result
    else:
        content = result
    frontmatter_dict, body = parse_frontmatter(content)
    return content, frontmatter_dict, body

def read_audit_scores() -> dict:
    audit_csv = VAULT_PATH / "00_CORE" / "vault_audit.csv"
    scores = {}
    if not audit_csv.exists():
        return scores
    with open(audit_csv, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                scores[row['Filename']] = float(row['Score'])
            except (ValueError, KeyError):
                continue
    return scores

def analyze_note_with_gemini(filename: str, body: str, frontmatter: dict, client: GeminiClient) -> dict:
    """Ask Gemini to classify the note with strict criteria."""
    prompt = f"""
You are a knowledge organization expert. Analyze the following note from a Markdown vault.

**Filename:** {filename}

**Current type:** {frontmatter.get('type', 'unknown')}
**Description:** {frontmatter.get('description', 'None')}

**Body (first 3000 chars):**
{body[:3000]}

**Classification rules (STRICT):**
- "playbook" – ONLY if the content is explicitly a HOW-TO or STEP-BY-STEP guide with:
  - Sequential numbered steps, checklists, or commands to execute
  - Configuration instructions (e.g., "Install X", "Run Y", "Set Z")
  - An explicit workflow or SOP that you would follow to achieve a specific outcome
  - Must read like an instruction manual, not just a description of how something works.
- "split_atomic" – the content covers multiple independent concepts, ideas, or tools that can stand alone (e.g., comparing 5 different models, or covering architecture + workflow + benchmarks).
- "keep_atomic" – the content covers a single cohesive concept, insight, or reference (even if it has some structure, it's not a step-by-step execution guide).

**Examples:**
- "A - Setting Up OmniRoute.md" with "Step 1, Step 2..." → playbook
- "A - Systems Thinking Framework.md" explaining a theory → keep_atomic (it's one concept)
- "A - DeepSeek Overview vs Kimi vs Qwen.md" comparing 3 models → split_atomic (each model is a separate concept)

Provide your reasoning in 1-2 sentences.

**Output format (YAML only):**
recommendation: playbook | split_atomic | keep_atomic
confidence: high | medium | low
reasoning: "Your reasoning here"
"""
    try:
        response = client.generate_content(prompt)
        result = {}
        for line in response.split('\n'):
            line = line.strip()
            if ':' in line:
                key, val = line.split(':', 1)
                key = key.strip().lower()
                val = val.strip().strip('"').strip("'")
                result[key] = val
        return result
    except Exception as e:
        print(f"   ❌ Gemini error: {e}")
        return {"recommendation": "error", "reasoning": str(e)}

def main():
    print("🧠 Analyzing vault notes for breakdown recommendations (v2 - Strict)...")

    try:
        client = GeminiClient()
        client.test_connection()
        print("✅ Gemini client ready.")
    except Exception as e:
        print(f"❌ Failed to initialize Gemini: {e}")
        sys.exit(1)

    audit_scores = read_audit_scores()
    vault_path = VAULT_PATH
    note_files = [f for f in vault_path.glob("*.md") if f.parent == vault_path]

    if not note_files:
        print("⚠️ No notes found in vault root.")
        return

    to_analyze = []
    for f in note_files:
        if is_system_file(f.name):
            continue
        _, _, body = get_note_content(f)
        word_count = len(body.split())
        if word_count < MIN_WORDS:
            continue
        to_analyze.append((f, body, word_count))

    if not to_analyze:
        print(f"✅ No notes longer than {MIN_WORDS} words found.")
        return

    print(f"📄 Found {len(to_analyze)} notes to analyze.")

    results = []
    for idx, (filepath, body, word_count) in enumerate(to_analyze, 1):
        print(f"\n[{idx}/{len(to_analyze)}] Analyzing: {filepath.name} ({word_count} words)")
        _, frontmatter, _ = get_note_content(filepath)
        recommendation = analyze_note_with_gemini(filepath.name, body, frontmatter, client)

        current_score = audit_scores.get(filepath.name, "N/A")
        if isinstance(current_score, float):
            current_score = f"{current_score:.1f}"

        results.append({
            "Filename": filepath.name,
            "Word_Count": word_count,
            "Current_Type": frontmatter.get("type", "unknown"),
            "Current_Score": current_score,
            "Recommendation": recommendation.get("recommendation", "error"),
            "Confidence": recommendation.get("confidence", "unknown"),
            "Reasoning": recommendation.get("reasoning", "No reasoning provided")
        })

        if idx < len(to_analyze):
            print("   ⏳ Pausing 15s...")
            time.sleep(15)

    output_csv = vault_path / "00_CORE" / "note_breakdown_recommendations_v2.csv"
    output_csv.parent.mkdir(exist_ok=True)

    with open(output_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)

    print(f"\n✅ Report saved to: {output_csv}")

    rec_counts = {}
    for r in results:
        rec = r["Recommendation"]
        rec_counts[rec] = rec_counts.get(rec, 0) + 1

    print("\n📊 Summary:")
    for rec, count in rec_counts.items():
        print(f"   {rec}: {count}")
    print("\n🎉 Analysis complete. Review the CSV and decide which notes to split or keep.")

if __name__ == "__main__":
    main()