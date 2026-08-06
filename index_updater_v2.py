#!/usr/bin/env python3
"""
index_updater_v2.py - Updated for Flat Vault
Version: 3.1 (Fixed tuple return from read_file_safe)
"""

import re
from pathlib import Path
import sys
from datetime import datetime

sys.path.append(str(Path(__file__).parent))
try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, write_file_safe
except ImportError:
    from dataclasses import dataclass

    @dataclass
    class VAULT_CONFIG:
        vault_path: Path = Path(r"C:\USERS\TODDK\DOCUMENTS\BRAIN")
        backup_dir: Path = Path(r"C:\USERS\TODDK\Local Documents\Vault_Backups")

    VAULT_CONFIG = VAULT_CONFIG()


EXCLUDED_DIRS = {
    ".obsidian", "00_CORE", "Templates", "Developer",
    "Personal", "Taxes", "Vault_Backups", "WindowsPowerShell",
    ".git", ".trash", "__pycache__"
}


def get_root_markdown_files(vault_path: Path) -> list[Path]:
    """Return .md files directly in the vault root."""
    root_files = []
    for f in vault_path.glob("*.md"):
        if f.parent == vault_path:
            root_files.append(f)
    return sorted(root_files)


def update_index_md(vault_path: Path, root_files: list[Path]):
    index_path = vault_path / "Index.md"
    if not index_path.exists():
        print("⚠️  Index.md not found.")
        return

    # --- FIX: read_file_safe returns tuple ---
    result = read_file_safe(index_path)
    if isinstance(result, tuple):
        content, _ = result
    else:
        content = result

    start_marker = "#### ROOT VAULT – All Other Notes (Flat)"
    end_marker = "#### Navigation Rules for Agents (Flat Vault Update)"

    start_idx = content.find(start_marker)
    end_idx = content.find(end_marker)

    if start_idx == -1 or end_idx == -1:
        print("⚠️  Could not find ROOT VAULT markers in Index.md.")
        return

    file_links = []
    for f in root_files:
        if f.name == "Index.md":
            continue
        # Skip system files that belong in 00_CORE
        if f.name in ["Automated Ingestion Protocol.md", "data_schema.md", "graph_map.md",
                      "maintenance_playbook.md", "system_instructions.md",
                      "System_Persona_Parameters.md", "YT_Analysis.md", "YT_Ingestor_v5.md",
                      "Vault_Manifest.md", "Production_Hub_Hardware_Profile.md",
                      "Hardware Profile - Production Hub (HP EliteBook 840 G5).md",
                      "Hardware Profile - Research Engine (Surface Pro X).md",
                      "CDE_BrainOS_State_Recap.md", "BrainOS_Master_State_Recap.md"]:
            continue
        file_links.append(f"- [[{f.name}]]")

    if not file_links:
        file_links.append("*No root-level notes found.*")

    new_root_section = f"{start_marker}\n*These files are physically at the root. Grouped alphabetically.*\n\n"
    new_root_section += "\n".join(file_links)
    new_root_section += f"\n\n{end_marker}"

    new_content = content[:start_idx] + new_root_section + content[end_idx + len(end_marker):]

    write_file_safe(index_path, new_content)
    print(f"✅ Index.md updated with {len(file_links)} root files.")


def main():
    vault_path = VAULT_CONFIG.vault_path
    print(f"📂 Scanning vault root: {vault_path}")

    root_files = get_root_markdown_files(vault_path)
    print(f"🔍 Found {len(root_files)} Markdown files at root.")

    update_index_md(vault_path, root_files)

    print("\n🎉 Index update complete.")


if __name__ == "__main__":
    main()