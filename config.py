# config.py
"""
Centralized Configuration Module for Brain OS.
Defines vault paths, backup settings, and shared parameters to avoid duplication across scripts.
"""

import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Set, Dict, List

@dataclass
class VaultConfig:
    # Root folder of your Obsidian Brain Vault
    vault_path: Path = Path(r"C:\USERS\TODDK\DOCUMENTS\BRAIN")
    
    # Backup folder for file safety
    backup_dir: Path = Path(r"C:\USERS\TODDK\Local Documents\Vault_Backups")
    
    # Sub-directories inside your vault
    active_dir_name: str = "01_ACTIVE"
    knowledge_dir_name: str = "02_KNOWLEDGE"
    core_dir_name: str = "00_CORE"
    
    # Local transcripts folder (relative to script or absolute)
    transcript_dir_name: str = "transcripts"
    
    # Common system files
    index_filename: str = "Index.md"
    graph_filename: str = "graph_map.md"
    manifest_filename: str = "Vault_Manifest.md"
    
    # System metadata and Open Knowledge Format requirements
    mandatory_yaml_keys: List[str] = field(default_factory=lambda: ["type", "title", "description"])
    
    @property
    def active_path(self) -> Path:
        return self.vault_path / self.active_dir_name

    @property
    def knowledge_path(self) -> Path:
        return self.vault_path / self.knowledge_dir_name

    @property
    def core_path(self) -> Path:
        return self.vault_path / self.core_dir_name

    @property
    def index_path(self) -> Path:
        return self.vault_path / self.index_filename

    @property
    def graph_path(self) -> Path:
        return self.vault_path / self.graph_filename

    @property
    def manifest_path(self) -> Path:
        return self.vault_path / self.manifest_filename

# Singleton instance for universal import
VAULT_CONFIG = VaultConfig()

if __name__ == "__main__":
    print("--- Brain OS Config Check ---")
    print(f"Vault Root:       {VAULT_CONFIG.vault_path}")
    print(f"Active Folder:    {VAULT_CONFIG.active_path}")
    print(f"Knowledge Folder: {VAULT_CONFIG.knowledge_path}")
    print(f"Backup Dir:       {VAULT_CONFIG.backup_dir}")
