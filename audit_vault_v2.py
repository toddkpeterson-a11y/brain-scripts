# audit_vault_v2.py
"""
Vault Compliance Auditor (v2 Flat & Typed-Edge Edition)
Location: C:/Users/ToddK/Documents/Developer/brain-scripts/audit_vault_v2.py

Scans the flat Markdown vault to grade files against metadata standards, 
link density, and typed edge completeness. Excludes system and private folders.
"""

import os
import re
import csv
import sys
from pathlib import Path
from typing import List, Dict, Any, Tuple

# --- Vault Path & Exclusion Configuration ---
# Uses OS environment variable if set, otherwise defaults to local Brain path
DEFAULT_VAULT_PATH = Path("C:/Users/ToddK/Documents/Brain")
VAULT_ROOT = Path(os.getenv("VAULT_ROOT", DEFAULT_VAULT_PATH))

# Folders to completely ignore during the audit sweep
EXCLUDED_FOLDERS = {
    "00_CORE",
    "Templates",
    "Personal",
    "Google AI Studio",
    ".obsidian",
    ".git",
    ".trash",
    "scripts"
}

# --- OKF Metadata Standards & Typed Edges ---
MANDATORY_KEYS = ["type", "title", "description", "tags", "status", "last_updated"]
TYPED_EDGE_KEYS = ["supports", "depends_on", "contradicts", "derived_from"]


def parse_frontmatter(content: str) -> Tuple[Dict[str, Any], str]:
    """
    Extracts YAML frontmatter dictionary and remaining markdown body.
    """
    frontmatter = {}
    body = content

    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            raw_yaml = parts[1]
            body = parts[2].strip()

            # Parse simple YAML key-values without heavy pyyaml dependency
            current_key = None
            for line in raw_yaml.splitlines():
                line_str = line.strip()
                if not line_str or line_str.startswith("#"):
                    continue

                if ":" in line_str and not line_str.startswith("-"):
                    k, v = line_str.split(":", 1)
                    current_key = k.strip()
                    val = v.strip().strip("\"'")
                    if val:
                        frontmatter[current_key] = val
                    else:
                        frontmatter[current_key] = []
                elif line_str.startswith("-") and current_key:
                    val = line_str.lstrip("- ").strip().strip("\"'")
                    if isinstance(frontmatter[current_key], list):
                        frontmatter[current_key].append(val)
                    else:
                        frontmatter[current_key] = [val]

    return frontmatter, body


def calculate_file_score(metadata: Dict[str, Any], body: str) -> Dict[str, Any]:
    """
    Grades file based on metadata completeness, typed edges, and content health.
    Total score: 0 to 100.
    """
    score = 0.0

    # 1. Mandatory Metadata Keys (40 points)
    found_mandatory = [k for k in MANDATORY_KEYS if k in metadata and metadata[k]]
    mandatory_score = (len(found_mandatory) / len(MANDATORY_KEYS)) * 40.0
    score += mandatory_score

    # 2. Typed Edges Check (20 points)
    found_edges = [k for k in TYPED_EDGE_KEYS if k in metadata and metadata[k]]
    edge_score = (len(found_edges) / len(TYPED_EDGE_KEYS)) * 20.0 if found_edges else 0.0
    score += edge_score

    # 3. Internal Links Density ([[Note]]) (20 points)
    internal_links = re.findall(r"\[\[(.*?)\]\]", body)
    if len(internal_links) >= 3:
        score += 20.0
    elif len(internal_links) > 0:
        score += 10.0

    # 4. Content Structure & Word Count (20 points)
    word_count = len(body.split())
    if word_count >= 50:
        score += 10.0
    if re.search(r"^#+\s", body, re.MULTILINE):  # Has markdown headings
        score += 10.0

    return {
        "Score": round(score, 1),
        "Mandatory_Keys": f"{len(found_mandatory)}/{len(MANDATORY_KEYS)}",
        "Typed_Edges": len(found_edges),
        "Internal_Links": len(internal_links),
        "Word_Count": word_count
    }


def audit_vault() -> List[Dict[str, Any]]:
    """
    Traverses the vault directory and audits all active markdown notes.
    """
    if not VAULT_ROOT.exists():
        print(f"❌ [ERROR] Vault directory not found at: {VAULT_ROOT}")
        sys.exit(1)

    print(f"🔍 Starting Vault Audit on: {VAULT_ROOT}")
    print(f"🚫 Ignoring control folders: {', '.join(sorted(EXCLUDED_FOLDERS))}\n")

    results = []

    for root, dirs, files in os.walk(VAULT_ROOT):
        # Prune excluded directories in-place so os.walk skips them recursively
        dirs[:] = [d for d in dirs if d not in EXCLUDED_FOLDERS]

        for file in files:
            if not file.endswith(".md"):
                continue

            file_path = Path(root) / file
            rel_path = file_path.relative_to(VAULT_ROOT)

            try:
                content = file_path.read_text(encoding="utf-8")
            except Exception as e:
                print(f"⚠️ Could not read file {rel_path}: {e}")
                continue

            metadata, body = parse_frontmatter(content)
            grade = calculate_file_score(metadata, body)

            results.append({
                "Filename": file,
                "Relative_Path": str(rel_path),
                "Type": metadata.get("type", "UNKNOWN"),
                "Status": metadata.get("status", "ACTIVE"),
                "Score": grade["Score"],
                "Mandatory_Keys": grade["Mandatory_Keys"],
                "Typed_Edges": grade["Typed_Edges"],
                "Internal_Links": grade["Internal_Links"],
                "Word_Count": grade["Word_Count"]
            })

    return results


def print_summary(results: List[Dict[str, Any]]) -> None:
    """
    Outputs compliance distribution metrics to console and writes vault_audit.csv.
    """
    total_files = len(results)
    if total_files == 0:
        print("⚠️ No markdown files found to audit.")
        return

    avg_score = sum(r["Score"] for r in results) / total_files
    excellent = [r for r in results if r["Score"] >= 80]
    good = [r for r in results if 60 <= r["Score"] < 80]
    needs_work = [r for r in results if 40 <= r["Score"] < 60]
    poor = [r for r in results if r["Score"] < 40]

    print("📊 Audit Complete!")
    print(f"   Total Notes Audited: {total_files}")
    print(f"   Average Quality Score: {avg_score:.1f} / 100")
    print("\n📈 Score Distribution:")
    print(f"   🟢 Excellent (80-100): {len(excellent)}")
    print(f"   🟡 Good (60-79):       {len(good)}")
    print(f"   🟠 Needs Work (40-59): {len(needs_work)}")
    print(f"   🔴 Poor (0-39):        {len(poor)}")

    # Save CSV report to 00_CORE or Vault Root
    output_dir = VAULT_ROOT / "00_CORE" if (VAULT_ROOT / "00_CORE").exists() else VAULT_ROOT
    output_csv = output_dir / "vault_audit.csv"

    try:
        with open(output_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)
        print(f"\n✅ Audit report saved to: {output_csv}")
    except Exception as e:
        print(f"❌ Failed to write CSV report: {e}")


if __name__ == "__main__":
    audit_data = audit_vault()
    print_summary(audit_data)