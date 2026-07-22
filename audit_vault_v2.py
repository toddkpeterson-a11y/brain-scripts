# audit_vault_v2.py
"""
Vault Compliance Auditor (v2 Modular Edition).
Scans active and knowledge markdown folders to grade files against OKF metadata standards.
Uses centralized config.py and vault_utils.py.
"""

import sys
import csv
from pathlib import Path
from typing import List, Dict, Any

# Ensure we can import config and vault_utils if located in current folder or parent
sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, parse_frontmatter, parse_yaml_simple
except ImportError:
    print("[ERROR] Could not import 'config' or 'vault_utils'. Please ensure config.py and vault_utils.py are in the same folder.")
    sys.exit(1)

def calculate_file_score(metadata: Dict[str, Any], body: str) -> float:
    """
    Grades file based on metadata completeness and formatting standard.
    Total score: 0 to 100.
    """
    score = 0.0
    
    # 1. Mandatory YAML Frontmatter fields (45% max)
    mandatory = VAULT_CONFIG.mandatory_yaml_keys
    found_mandatory_count = sum(1 for k in mandatory if k in metadata and metadata[k])
    score += (found_mandatory_count / len(mandatory)) * 45.0
    
    # 2. Helpful secondary tags (25% max)
    optional_keys = ["tags", "topics", "status", "priority"]
    found_optional_count = sum(1 for k in optional_keys if k in metadata and metadata[k])
    score += (found_optional_count / len(optional_keys)) * 25.0
    
    # 3. Linked connectivity status (15% max)
    # Check if the body text contains outbound wiki links [[Another File]]
    if "[[" in body:
        score += 15.0
        
    # 4. Content depth (15% max)
    words = len(body.split())
    if words > 500:
        score += 15.0
    elif words > 150:
        score += 10.0
    elif words > 50:
        score += 5.0
        
    return round(score, 1)

def grade_priority(score: float, has_url: bool) -> str:
    if score >= 80:
        return "Low - Good"
    elif score >= 60:
        return "Low - Monitor"
    elif not has_url and score < 40:
        return "High - Restore URL"
    elif score < 50:
        return "High - Improve"
    else:
        return "Medium - Review"

def scan_folder(folder_path: Path) -> List[Dict[str, Any]]:
    results = []
    if not folder_path.exists():
        print(f"  [WARN] Path does not exist: {folder_path}")
        return results
        
    for file_path in folder_path.rglob("*.md"):
        # Ignore dotfiles, temp files, trash backups
        if file_path.name.startswith(".") or ".trash" in file_path.parts:
            continue
            
        try:
            content, enc = read_file_safe(file_path)
            fm_text, _, body = parse_frontmatter(content)
            metadata = parse_yaml_simple(fm_text) if fm_text else {}
            
            # Audit specifics
            score = calculate_file_score(metadata, body)
            
            # Check fields
            has_url = "url" in metadata or "Video URL" in metadata or "Source URL" in metadata
            has_video = "Video URL" in metadata or ("url" in metadata and "youtube" in str(metadata.get("url", "")))
            
            priority = grade_priority(score, has_url)
            
            results.append({
                "Filename": file_path.name,
                "RelativePath": file_path.relative_to(VAULT_CONFIG.vault_path),
                "Encoding": enc,
                "Score": score,
                "Type": metadata.get("type", "Unknown"),
                "Title": metadata.get("title", "Untitled"),
                "HasURL": "Yes" if has_url else "No",
                "HasVideo": "Yes" if has_video else "No",
                "Priority": priority,
                "WordCount": len(body.split())
            })
        except Exception as e:
            print(f"  [ERROR] Failed to audit file {file_path.name}: {e}")
            
    return results

def run_audit():
    print(f"🔍 Scanning vault at: {VAULT_CONFIG.vault_path}")
    
    all_results = []
    all_results.extend(scan_folder(VAULT_CONFIG.active_path))
    all_results.extend(scan_folder(VAULT_CONFIG.knowledge_path))
    
    if not all_results:
        print("[!] No markdown files found to audit. Check vault_path config.")
        return
        
    total_files = len(all_results)
    files_with_url = sum(1 for r in all_results if r["HasURL"] == "Yes")
    files_with_video = sum(1 for r in all_results if r["HasVideo"] == "Yes")
    avg_score = sum(r["Score"] for r in all_results) / total_files
    
    # Calculate distributions
    excellent = [r for r in all_results if r["Score"] >= 80]
    good = [r for r in all_results if 60 <= r["Score"] < 80]
    needs_work = [r for r in all_results if 40 <= r["Score"] < 60]
    poor = [r for r in all_results if r["Score"] < 40]
    
    print("\n📊 Audit Complete!")
    print(f"   Total files:   {total_files}")
    print(f"   Files with URL:{files_with_url}")
    print(f"   Files with Video:{files_with_video}")
    print(f"   Average score: {avg_score:.1f}")
    
    print("\n📈 Score Distribution:")
    print(f"   Excellent (80-100): {len(excellent)}")
    print(f"   Good (60-79):       {len(good)}")
    print(f"   Needs Work (40-59): {len(needs_work)}")
    print(f"   Poor (0-39):        {len(poor)}")
    
    # Save results to vault_audit.csv in Vault Root
    output_csv = VAULT_CONFIG.vault_path / "vault_audit.csv"
    try:
        with open(output_csv, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=all_results[0].keys())
            writer.writeheader()
            writer.writerows(all_results)
        print(f"\n✅ Compliance Audit saved to: {output_csv}")
    except Exception as e:
        print(f"\n[!] Failed to save CSV output: {e}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Modular Vault Auditor")
    parser.add_argument("--vault", type=str, help="Override default vault path")
    args = parser.parse_args()
    
    if args.vault:
        VAULT_CONFIG.vault_path = Path(args.vault)
        
    run_audit()
