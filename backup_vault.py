import os
import shutil
from datetime import datetime
from pathlib import Path
from config import VAULT_CONFIG

def backup_vault():
    """Safely back up the Obsidian vault to the configured backup directory."""
    vault_path = Path(VAULT_CONFIG.vault_path)
    
    # Resolve backup directory
    backup_base = Path(VAULT_CONFIG.backup_dir) if VAULT_CONFIG.backup_dir else vault_path.parent / "Vault_Backups"
    
    print(f"🔍 Initializing backup sequence...")
    print(f"   Source Vault:       {vault_path}")
    print(f"   Backup Destination: {backup_base}")
    
    if not vault_path.exists():
        print(f"❌ [ERROR] Source Vault path does not exist: {vault_path}")
        return False
        
    # Create timestamped folder name
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_folder_name = f"Vault_Backup_{timestamp}"
    target_backup_dir = backup_base / backup_folder_name
    
    # Folders to exclude from backup (keeps size down)
    exclude_dirs = {'.git', '.trash', '.obsidian'}
    
    try:
        os.makedirs(target_backup_dir, exist_ok=True)
        print(f"📂 Created backup directory: {target_backup_dir}")
        
        copied_count = 0
        skipped_count = 0
        
        for root, dirs, files in os.walk(vault_path):
            # Modify dirs in-place to skip excluded directories
            dirs[:] = [d for d in dirs if d not in exclude_dirs]
            
            # Compute relative path to maintain structure
            rel_path = Path(root).relative_to(vault_path)
            dest_root = target_backup_dir / rel_path
            
            os.makedirs(dest_root, exist_ok=True)
            
            for file in files:
                src_file = Path(root) / file
                dest_file = dest_root / file
                
                # Copy the file
                shutil.copy2(src_file, dest_file)
                copied_count += 1
                
        print(f"\n✅ [SUCCESS] Vault backup completed successfully!")
        print(f"   Total Files Copied: {copied_count}")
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
