import os
import shutil
from datetime import datetime

# --- CONFIGURATION ---
# Path to your active flat Obsidian vault inside Google Drive
VAULT_DIR = r"C:\Users\ToddK\Documents\BRAIN"

# Path to your secure local offline backup directory (outside GDrive)
BACKUP_PARENT_DIR = r"C:\Users\ToddK\Local Documents\Vault_Backups"
# ---------------------

def run_backup():
    if not os.path.exists(VAULT_DIR):
        print(f"Error: Active Vault directory not found at {VAULT_DIR}")
        return

    # Create timestamped folder name (e.g., Vault_Backup_20260721_125242)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_folder_name = f"Vault_Backup_{timestamp}"
    destination_path = os.path.join(BACKUP_PARENT_DIR, backup_folder_name)

    print(f"Starting local backup of: {VAULT_DIR}")
    try:
        # Copy the entire directory tree recursively
        shutil.copytree(VAULT_DIR, destination_path)
        print(f"Backup successfully completed!")
        print(f"Saved to: {destination_path}")
    except Exception as e:
        print(f"Backup failed: {str(e)}")

if __name__ == "__main__":
    run_backup()