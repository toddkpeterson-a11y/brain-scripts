#!/usr/bin/env python3
"""
extract_pdfs.py – Standalone PDF Text Extraction for BrainOS
Location: C:/Users/ToddK/Documents/Developer/brain-scripts/extract_pdfs.py

Scans the PDFs folder inside your vault, extracts text from each PDF,
and creates a fully compliant Markdown note in the vault root with:
- YAML frontmatter (type, title, description, tags, status, folder, last_updated, source_document)
- Domain tag: #domain/thinking (PDF extracts are knowledge assets)
- Extracted text body
- Source attribution section

Tracks processed PDFs to avoid duplication.

Requirements: pip install PyPDF2  (or pdfplumber for better extraction)
"""

import os
import sys
from pathlib import Path
from datetime import datetime

# Try PyPDF2 first, fallback to pdfplumber if available
try:
    import PyPDF2
    USE_PDFPLUMBER = False
except ImportError:
    try:
        import pdfplumber
        USE_PDFPLUMBER = True
    except ImportError:
        print("❌ Neither PyPDF2 nor pdfplumber found.")
        print("   Install one: pip install PyPDF2  or  pip install pdfplumber")
        sys.exit(1)

# Add parent folder to path for config import
sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import write_file_safe
except ImportError as e:
    print(f"❌ Error importing Brain OS modules: {e}")
    print("   Make sure config.py and vault_utils.py are in the same folder.")
    sys.exit(1)

# ============================================================
# CONFIGURATION
# ============================================================
VAULT_PATH = VAULT_CONFIG.vault_path
PDF_FOLDER = VAULT_PATH / "PDFs"          # Folder containing your PDFs
OUTPUT_FOLDER = VAULT_PATH                # Where to save Markdown notes (vault root)
MANIFEST_FILE = Path(__file__).parent / "processed_pdfs.txt"

# ============================================================
# HELPERS
# ============================================================

def load_manifest() -> set:
    """Return set of already processed PDF filenames."""
    if not MANIFEST_FILE.exists():
        return set()
    with open(MANIFEST_FILE, 'r', encoding='utf-8') as f:
        return {line.strip() for line in f if line.strip()}

def add_to_manifest(filename: str) -> None:
    """Add a processed PDF filename to the manifest."""
    with open(MANIFEST_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{filename}\n")
    print(f"   📝 Added to manifest: {filename}")

def extract_text_from_pdf(pdf_path: Path) -> str:
    """Extract text using PyPDF2 or pdfplumber."""
    if USE_PDFPLUMBER:
        try:
            with pdfplumber.open(pdf_path) as pdf:
                text = ""
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"
                return text.strip()
        except Exception as e:
            print(f"   ❌ pdfplumber error: {e}")
            return ""
    else:
        try:
            with open(pdf_path, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                text = ""
                for page in reader.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"
                return text.strip()
        except Exception as e:
            print(f"   ❌ PyPDF2 error: {e}")
            return ""

def generate_markdown(pdf_name: str, text: str) -> str:
    """
    Create a fully compliant Markdown note with frontmatter,
    including the required #domain/thinking tag.
    """
    base_name = pdf_name.replace('.pdf', '').replace('.PDF', '')
    title = base_name[:100] if len(base_name) > 100 else base_name
    description = text[:200].replace('\n', ' ').strip()
    if len(description) > 200:
        description = description[:200] + "..."

    # ✅ DOMAIN TAG ADDED HERE – all PDF extracts are knowledge assets
    tags = ["#domain/thinking", "#pdf", "#extracted"]
    if "report" in base_name.lower():
        tags.append("#report")
    if "guide" in base_name.lower():
        tags.append("#guide")
    if "manual" in base_name.lower():
        tags.append("#manual")
    if "whitepaper" in base_name.lower() or "white paper" in base_name.lower():
        tags.append("#whitepaper")
    tags_str = ", ".join(tags)

    today = datetime.now().strftime('%Y-%m-%d')

    frontmatter = f"""---
type: knowledge_asset
title: "{title}"
description: "{description}"
tags: [{tags_str}]
status: active
folder: root
last_updated: {today}
source_document: "{pdf_name}"
confidence: medium
---

# {title}

## Extracted Content

{text}

## Source
- **Document:** {pdf_name}
- **Extracted on:** {today}
- **Note:** Text automatically extracted from PDF. Manual review recommended for accuracy.
"""
    return frontmatter

def process_pdfs():
    """Main processing loop."""
    if not PDF_FOLDER.exists():
        print(f"⚠️ PDF folder not found: {PDF_FOLDER}")
        print("   Please create it and add your PDFs, or change PDF_FOLDER in the script.")
        return

    pdf_files = list(PDF_FOLDER.glob("*.pdf")) + list(PDF_FOLDER.glob("*.PDF"))
    if not pdf_files:
        print(f"⚠️ No PDFs found in {PDF_FOLDER}")
        return

    manifest = load_manifest()
    to_process = [f for f in pdf_files if f.name not in manifest]
    skipped = len(pdf_files) - len(to_process)

    if skipped > 0:
        print(f"⏭️ Skipping {skipped} already processed PDF(s) (from manifest).")
    if not to_process:
        print("✅ All PDFs have already been processed.")
        return

    print(f"📂 Found {len(to_process)} new PDF(s) to process.")
    print(f"📁 Output folder: {OUTPUT_FOLDER}")

    success_count = 0
    for pdf_file in to_process:
        print(f"\n📄 Processing: {pdf_file.name}")
        text = extract_text_from_pdf(pdf_file)
        if not text:
            print(f"   ⚠️ No text extracted – skipping.")
            continue

        md_content = generate_markdown(pdf_file.name, text)
        md_filename = pdf_file.stem + ".md"
        output_path = OUTPUT_FOLDER / md_filename

        # Avoid overwriting existing notes
        if output_path.exists():
            md_filename = pdf_file.stem + "_extract.md"
            output_path = OUTPUT_FOLDER / md_filename

        write_file_safe(output_path, md_content)
        print(f"   ✅ Saved: {output_path.name}")
        add_to_manifest(pdf_file.name)
        success_count += 1

    print("\n" + "=" * 50)
    print(f"📊 PDF Extraction Complete:")
    print(f"   ✅ Successfully processed: {success_count}")
    print("=" * 50)

if __name__ == "__main__":
    process_pdfs()