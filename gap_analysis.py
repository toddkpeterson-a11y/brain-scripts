#!/usr/bin/env python3
"""
gap_analysis.py - Run knowledge gap analysis using Gemini (no credit required).
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent))

try:
    from gemini_client import GeminiClient
    from vault_utils import read_file_safe
except ImportError as e:
    print(f"❌ Error importing modules: {e}")
    sys.exit(1)

VAULT_PATH = Path(r"C:\Users\toddk\Documents\Brain")

def get_all_note_names_and_summaries(vault_path: Path):
    """Collect filenames and brief summaries (first 200 chars) of all notes."""
    notes_info = []
    for md_file in vault_path.glob("*.md"):
        if md_file.parent == vault_path:
            try:
                content, _ = read_file_safe(md_file)
                # Extract first 200 chars as summary
                preview = content[:200].replace('\n', ' ')
                notes_info.append(f"- {md_file.name}: {preview}...")
            except Exception:
                notes_info.append(f"- {md_file.name}: (unable to read)")
    return "\n".join(notes_info)

def main():
    client = GeminiClient()
    print("📚 Reading vault index...")
    notes_summary = get_all_note_names_and_summaries(VAULT_PATH)

    prompt = f"""You are a knowledge architect analyzing a personal BrainOS vault. Your task is to identify knowledge gaps.

Here is the list of all notes in the vault (filename + first 200 chars of content):

{notes_summary}

**Task:**
1. Identify the main topics/themes present (look at filenames and summaries).
2. Find topics that are:
   - Mentioned in passing but not explained in depth.
   - Have a high-level note but no detailed implementation note.
   - Are missing entirely but would be valuable for a BrainOS.

3. Provide a structured output:
   - **Covered Topics:** List the main themes you found (with confidence level).
   - **Gaps (High Priority):** Topics that are mentioned but underdeveloped.
   - **Gaps (Medium Priority):** Topics that are missing but relevant.
   - **Recommended Next Steps:** 3-5 specific notes to create or deepen.

Be specific. For each gap, tell me:
- Why it's a gap
- What a good note would contain
- Which existing notes could link to it

Output in the same format as before:
## Covered Topics
...
## Gaps (High Priority)
...
## Gaps (Medium Priority)
...
## Recommended Next Steps
...
"""

    print("🧠 Analyzing knowledge gaps with Gemini...")
    response = client.generate_content(prompt)
    print("\n" + "=" * 60)
    print(response)
    print("\n" + "=" * 60)

if __name__ == "__main__":
    main()