import csv
from pathlib import Path

AUDIT_CSV = Path(r"C:\Users\ToddK\Documents\Brain\00_CORE\vault_audit.csv")

def main():
    if not AUDIT_CSV.exists():
        print(f"❌ Audit file not found: {AUDIT_CSV}")
        print("   Run python audit_vault_v2.py first.")
        return

    poor = []
    low = []
    others = []

    with open(AUDIT_CSV, encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                score = float(row['Score'])
                if score < 40:
                    poor.append(row)
                elif score < 60:
                    low.append(row)
                else:
                    others.append(row)
            except ValueError:
                continue

    print("\n" + "=" * 60)
    print("📊 VAULT SCORE BREAKDOWN")
    print("=" * 60)
    print(f"🟢 Excellent (80-100):   {len(others) - len([r for r in others if float(r['Score']) < 80]) if others else 0}")
    print(f"🟡 Good (60-79):         {len([r for r in others if 60 <= float(r['Score']) < 80])}")
    print(f"🟠 Low (40-59):          {len(low)}")
    print(f"🔴 Poor (<40):           {len(poor)}")
    print("=" * 60)

    if poor:
        print("\n🔴 POOR NOTES (Score < 40):")
        for row in poor:
            print(f"  📄 {row['Filename']} (Score: {row['Score']})")
    else:
        print("\n🔴 No poor notes found. Great!")

    if low:
        print("\n🟠 LOW NOTES (Score 40-59):")
        for row in low:
            print(f"  📄 {row['Filename']} (Score: {row['Score']})")
    else:
        print("\n🟠 No low notes found. Well done!")

    print("\n" + "=" * 60)
    print("💡 Next steps:")
    if poor or low:
        print("   - Review these files manually for missing metadata or content.")
        print("   - Run enhance_low_scoring_notes.py again (it may have missed some).")
        print("   - If they are system files (like graph_map.md), ignore them.")
    else:
        print("   🎉 All notes score 60+ – your vault is in great shape!")

if __name__ == "__main__":
    main()