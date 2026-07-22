# reingest_vague_notes_v14.py
"""
Modular self-healing Open Knowledge Format (OKF) Note Re-ingestion Engine (v14 Standard).
Consolidates transcript extraction, dynamic model discovery, local fuzzy file matching,
and the unified REST GeminiClient to mass-repair metadata and compliance scores.
"""

import os
import sys
import argparse
from pathlib import Path
from typing import List, Dict, Any, Tuple

# Ensure we can import shared modules
sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import (
        read_file_safe,
        write_file_safe,
        parse_frontmatter,
        parse_yaml_simple,
        strip_timestamps
    )
    from gemini_client import GeminiClient
except ImportError:
    print("[ERROR] Could not import 'config', 'vault_utils', or 'gemini_client'.")
    print("Please make sure config.py, vault_utils.py, and gemini_client.py are in the same folder as this script.")
    sys.exit(1)

# Hybrid Matcher logic
def get_cleaned_words(name: str) -> List[str]:
    """Tokenize and clean words for fuzzy matching."""
    name_clean = re.sub(r'[^\w\s-]', ' ', name.lower())
    words = re.split(r'[\s_-]+', name_clean)
    ignored_terms = {"video", "transcript", "raw", "the", "and", "txt", "md", "v5", "v4"}
    return [w for w in words if w and w not in ignored_terms]

def calculate_hybrid_score(transcript_name: str, note_name: str) -> float:
    """
    Computes matching score between a transcript filename and an Obsidian note name.
    """
    import re
    t_words = get_cleaned_words(transcript_name)
    n_words = get_cleaned_words(note_name)
    
    if not t_words or not n_words:
        return 0.0
        
    score = 0.0
    for tw in t_words:
        for nw in n_words:
            if tw == nw:
                score += 2.0  # Exact match
            elif len(tw) >= 4 and len(nw) >= 4:
                # Partial roots match (e.g., 'employ' and 'employee')
                if tw.startswith(nw) or nw.startswith(tw):
                    score += 1.0
                    
    # Bonus for sequence alignment of words
    t_seq = " ".join(t_words)
    n_seq = " ".join(n_words)
    if t_seq in n_seq or n_seq in t_seq:
        score += 3.0
        
    return score

def find_best_local_transcript(note_filename: str, transcript_dir: Path) -> Tuple[Optional[Path], float]:
    """
    Scans the local transcripts folder and selects the highest matching transcript.
    """
    if not transcript_dir or not transcript_dir.exists():
        return None, 0.0
        
    best_file = None
    best_score = 0.0
    
    # Check all txt files in transcript folder
    for trans_file in transcript_dir.glob("*.txt"):
        score = calculate_hybrid_score(trans_file.name, note_filename)
        if score > best_score:
            best_score = score
            best_file = trans_file
            
    # Return match if it meets a reasonable confidence score
    if best_score >= 1.5:
        return best_file, best_score
    return None, 0.0

def restructure_note_content(client: GeminiClient, note_name: str, source_text: str, current_metadata: Dict[str, Any]) -> str:
    """
    Assembles prompt and sends REST POST call to restructure the note via Gemini.
    """
    # Load system prompt rules
    system_instruction = (
        "You are 'The Pilot' - a high-experience Technology Risk Manager and Master System Architect. "
        "Your task is to take raw notes or transcripts and restructure them into a compliant, professional "
        "Open Knowledge Format (OKF) Note. Strips all conversational noise, meta-talk, and pleasantries. "
        "Provide direct, high-substance technical specifications, structural parameters, or standard operating procedures (SOPs).\n\n"
        "Formatting Constraints:\n"
        "1. Start with a clean YAML Frontmatter block containing:\n"
        "   type: [SOP or Guide or Concept or Asset]\n"
        "   title: [Descriptive, formal document title]\n"
        "   description: [High-density 1-sentence description]\n"
        "   url: [Original source or video URL if provided in current metadata]\n"
        "   status: Active\n"
        "2. Follow immediately with the Markdown body. Structure with clear headers, bold lists, code blocks, or tables."
    )
    
    # Inject prior metadata to preserve historical parameters like URLs
    meta_str = "\n".join([f"{k}: {v}" for k, v in current_metadata.items() if v])
    prompt = (
        f"Document Name: {note_name}\n"
        f"Historical Frontmatter Metadata:\n{meta_str}\n\n"
        f"--- Raw Source Content (Transcript or Document Body) ---\n"
        f"{source_text}\n\n"
        "Please restructure this content to fit our high-density OKF standards. Ensure no core factual details are lost."
    )
    
    response = client.generate_content(prompt=prompt, system_instruction=system_instruction)
    if response.is_success:
        return response.content
    else:
        raise ValueError(response.error)

def run_reingest(dry_run: bool = False, transcript_folder_override: Optional[str] = None):
    client = GeminiClient()
    
    # Override defaults
    trans_dir = Path(transcript_folder_override) if transcript_folder_override else VAULT_CONFIG.vault_path / VAULT_CONFIG.transcript_dir_name
    
    print("================================================================================")
    print("      🚀 BRAIN OS MASTER INGESTION & HEALING SWEEP (v14 MODULAR) 🚀")
    print("================================================================================")
    print(f"[*] Target Vault: {VAULT_CONFIG.vault_path}")
    print(f"[*] Transcripts:  {trans_dir}")
    
    # Pre-flight API check to prevent loop failures
    if not dry_run:
        if not client.has_key:
            print("\n[!] CRITICAL ERROR: GEMINI_API_KEY environment variable is not set.")
            print("Please load your key in PowerShell first: $env:GEMINI_API_KEY=\"your_key\"\n")
            sys.exit(1)
            
        print("[*] Running pre-flight connection test...")
        best_model = client.discover_best_model()
        test_call = client.generate_content("Ping", system_instruction="Respond with: Pong")
        if not test_call.is_success:
            print(f"\n[!] CRITICAL ERROR: API Connection Verification Failed!")
            print(f"    Google API returned: {test_call.error}\n")
            sys.exit(1)
        print(f"[*] Pre-flight Success! Connected to key via active model: {best_model}\n")

    # Scan the vault folders
    target_folders = [VAULT_CONFIG.active_path, VAULT_CONFIG.knowledge_path]
    files_to_process = []
    
    for folder in target_folders:
        if folder.exists():
            for f in folder.rglob("*.md"):
                # Skip temp, indexes, system manifests
                if f.name.startswith(".") or any(sys_f in f.name for sys_f in [VAULT_CONFIG.index_filename, VAULT_CONFIG.graph_filename, VAULT_CONFIG.manifest_filename]):
                    continue
                files_to_process.append(f)
                
    if not files_to_process:
        print("[!] No active notes found to analyze. Check folder paths in config.py.")
        return
        
    print(f"[*] Located {len(files_to_process)} Markdown files. Running metadata audit...")
    
    processed = 0
    failed = 0
    
    for f_path in files_to_process:
        try:
            content, enc = read_file_safe(f_path)
            fm_text, _, body = parse_frontmatter(content)
            metadata = parse_yaml_simple(fm_text) if fm_text else {}
            
            # Check compliance: We trigger a restructure if the note is missing mandatory tags OR has poor content
            has_mandatory = all(k in metadata and metadata[k] for k in VAULT_CONFIG.mandatory_yaml_keys)
            word_count = len(body.split())
            
            # Note is "vague" or "unstructured" if it lacks metadata or is extremely thin
            is_vague = not has_mandatory or word_count < 100
            
            if is_vague:
                print(f"\n📄 [PROCESS] '{f_path.name}' is non-compliant. Repairing...")
                
                # Step A: Fuzzy search for a corresponding high-quality local transcript
                matched_transcript, score = find_best_local_transcript(f_path.name, trans_dir)
                raw_source = ""
                
                if matched_transcript:
                    print(f"  └─ 📁 Found local transcript: '{matched_transcript.name}' (Score: {score:.2f})")
                    trans_text, _ = read_file_safe(matched_transcript)
                    raw_source = strip_timestamps(trans_text)
                else:
                    print(f"  └─ ⚠️ No matching local transcript. Falling back to existing content.")
                    raw_source = body
                    
                if not raw_source.strip():
                    print(f"  └─ [SKIP] File is completely empty. Skipping.")
                    continue
                    
                # Step B: Call Gemini to build structured OKF file
                if dry_run:
                    print(f"  └─ [DRY-RUN] Would restructure with Gemini and save as clean UTF-8.")
                    processed += 1
                else:
                    print(f"  └─ 🧠 Submitting to {best_model}...")
                    updated_content = restructure_note_content(client, f_path.stem, raw_source, metadata)
                    
                    # Step C: Write file back with clean UTF-8
                    write_file_safe(f_path, updated_content, encoding='utf-8')
                    print(f"  └─ ✅ Success! File rewritten and standardized.")
                    processed += 1
                    
        except Exception as e:
            print(f"  └─ [FAILED] Error repairing '{f_path.name}': {e}")
            failed += 1
            
    print("\n================================================================================")
    print(f"Ingestion sweep complete!")
    print(f"  - Total processed/repaired: {processed}")
    print(f"  - Total failed:             {failed}")
    print("================================================================================")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Modular OKF Re-Ingestor")
    parser.add_argument("--vault", type=str, help="Override default vault path")
    parser.add_argument("--transcript-dir", type=str, help="Override default transcript folder")
    parser.add_argument("--dry-run", action="store_true", help="Audit matches without API execution")
    args = parser.parse_args()
    
    if args.vault:
        VAULT_CONFIG.vault_path = Path(args.vault)
    if args.transcript_dir:
        VAULT_CONFIG.transcript_dir_name = args.transcript_dir
        
    run_reingest(dry_run=args.dry_run)
