#!/usr/bin/env python3
"""
config.py - Central configuration for all Brain OS automation scripts.
"""
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class VAULT_CONFIG:
    # Correct path to your vault root (case‑sensitive, matches your filesystem)
    vault_path: Path = Path(r"c:\Users\toddk\Documents\Brain")
    backup_dir: Path = Path(r"c:\Users\toddk\Local Documents\Vault_Backups")

# Singleton instance
VAULT_CONFIG = VAULT_CONFIG()