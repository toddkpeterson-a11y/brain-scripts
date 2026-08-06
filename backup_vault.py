# backup_vault.py
"""
Vault Backup Utility (v2 Flat Architecture Edition)
Location: C:/Users/ToddK/Documents/Developer/brain-scripts/backup_vault.py

Safely creates timestamped snapshots of the Obsidian knowledge vault while 
skipping system control structures, template caches, private folders, and local git assets.
"""

import os
import shutil
from datetime import datetime
from pathlib import Path

# --- Vault Path & Exclusion Configuration ---
DEFAULT_VAULT_PATH = Path("C:/Users/ToddK/Documents/Brain")
VAULT_ROOT = Path(os.getenv("VAULT_ROOT", DEFAULT_VAULT_PATH))

# Resolve backup directory base (Defaults to a sibling 'Vault_Backups' folder)
DEFAULT_BACKUP_BASE = VAULT_ROOT.parent / "Vault_Backups"
BACKUP_BASE_DIR = Path(os.getenv("BACKUP_DIR", DEFAULT_BACKUP_BASE))

# Directories to exclude from the backup snapshot to optimize space and secure data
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

def backup_vault() -> bool:
    """Safely back up the Obsidian vault to the configured backup directory."""
    print(f"🔍 Initializing backup sequence...")
    print(f"   Source Vault:       {VAULT_ROOT}")
    print(f"   Backup Destination: {BACKUP_BASE_DIR}")
    
    if not VAULT_ROOT.exists():
        print(f"❌ [ERROR] Source Vault path does not exist: {VAULT_ROOT}")
        return False
        
    # Create timestamped folder name
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_folder_name = f"Vault_Backup_{timestamp}"
    target_backup_dir = BACKUP_BASE_DIR / backup_folder_name
    
    try:
        os.makedirs(target_backup_dir, exist_ok=True)
        print(f"📂 Created backup directory: {target_backup_dir}")
        
        copied_count = 0
        skipped_count = 0
        
        for root, dirs, files in os.walk(VAULT_ROOT):
            # Modify dirs in-place to prune excluded directories recursively
            dirs[:] = [d for d in dirs if d not in EXCLUDED_FOLDERS]
            
            # Compute relative path to maintain structure
            rel_path = Path(root).relative_to(VAULT_ROOT)
            dest_root = target_backup_dir / rel_path
            
            os.makedirs(dest_root, exist_ok=True)
            
            for file in files:
                src_file = Path(root) / file
                dest_file = dest_root / file
                
                try:
                    shutil.copy2(src_file, dest_file)
                    copied_count += 1
                except Exception as file_error:
                    print(f"⚠️ [WARN] Failed to copy {src_file.name}: {file_error}")
                    skipped_count += 1
                
        print(f"\n✅ [SUCCESS] Vault backup completed successfully!")
        print(f"   Total Files Copied: {copied_count}")
        if skipped_count > 0:
            print(f"   Files Skipped/Failed: {skipped_count}")
        print(f"   Destination:        {target_backup_dir}")
        return True
        
    except Exception as e:
        print(f"\n❌ [ERROR] Backup failed: {e}")
        # Clean up partial backup directory if created
        if target_backup_dir.exists():
            try:
                shutil.rmtree(target_backup_dir)
                print("🧹 Cleaned up partial backup folder.")
            except Exception as cleanup_error:
                print(f"⚠️ [WARN] Failed to clean up partial backup folder: {cleanup_error}")
        return False

if __name__ == "__main__":
    backup_vault()