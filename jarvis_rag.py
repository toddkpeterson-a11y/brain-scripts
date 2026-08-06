#!/usr/bin/env python3
"""
jarvis_rag.py – Conversational RAG for your BrainOS vault.
Location: C:/Users/ToddK/Documents/Developer/brain-scripts/jarvis_rag.py

Builds a vector index of all notes, then answers questions using Gemini.
Usage: python jarvis_rag.py
Then type your questions. Type 'exit' to quit.
"""

import os
import sys
from pathlib import Path
import re

# Add parent directory to path so we can import our own modules
sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, parse_frontmatter
    from gemini_client import GeminiClient
except ImportError as e:
    print(f"❌ Error importing Brain OS modules: {e}")
    print("   Make sure config.py, vault_utils.py, and gemini_client.py are in the same folder.")
    sys.exit(1)

# Install dependencies if missing
try:
    import chromadb
    from sentence_transformers import SentenceTransformer
except ImportError as e:
    print(f"❌ Missing dependency: {e}")
    print("   Install with: pip install chromadb sentence-transformers")
    sys.exit(1)

# ============================================================
# Configuration
# ============================================================
VAULT_PATH = VAULT_CONFIG.vault_path
EXCLUDED_DIRS = {
    ".obsidian", "00_CORE", "Templates", "Developer",
    "Personal", "Taxes", "Vault_Backups", "WindowsPowerShell",
    ".git", ".trash", "__pycache__"
}

# ============================================================
# Build the Vector Index
# ============================================================

def get_notes():
    """Yield (filename, content) for all .md files in the vault root."""
    for md_file in VAULT_PATH.glob("*.md"):
        if md_file.parent != VAULT_PATH:
            continue
        # Skip system files (optional)
        if md_file.name in ["Index.md", "graph_map.md", "data_schema.md", 
                           "maintenance_playbook.md", "system_instructions.md",
                           "System_Persona_Parameters.md", "YT_Analysis.md",
                           "YT_Ingestor_v5.md", "Vault_Manifest.md"]:
            continue
        try:
            content, _ = read_file_safe(md_file)
            # Extract just the body (skip frontmatter) for better embedding
            fm, body = parse_frontmatter(content)
            if not body.strip():
                body = content[:500]  # fallback
            yield md_file.stem, body
        except Exception as e:
            print(f"   ⚠️ Could not read {md_file.name}: {e}")

def build_index():
    """Create or load a ChromaDB collection of vault notes."""
    print("🧠 Building vector index of your vault...")
    
    # Initialize ChromaDB (persistent)
    client = chromadb.PersistentClient(path=str(VAULT_PATH / ".chroma_db"))
    collection_name = "brainos_notes"
    
    # Try to get existing collection
    try:
        collection = client.get_collection(collection_name)
        print(f"   ✅ Loaded existing index ({collection.count()} documents)")
        return collection
    except:
        pass
    
    # Create new collection
    collection = client.create_collection(name=collection_name)
    
    # Load embedding model (lightweight, runs locally)
    print("   Loading embedding model (this may take a moment on first run)...")
    model = SentenceTransformer('all-MiniLM-L6-v2')
    
    # Prepare data
    ids = []
    documents = []
    metadatas = []
    
    for idx, (filename, content) in enumerate(get_notes()):
        ids.append(f"note_{idx}")
        documents.append(content)
        metadatas.append({"filename": filename})
    
    if not ids:
        print("   ⚠️ No notes found to index.")
        return None
    
    # Generate embeddings in batches (to avoid memory issues)
    print(f"   Generating embeddings for {len(ids)} notes...")
    embeddings = model.encode(documents, show_progress_bar=True).tolist()
    
    # Add to ChromaDB
    collection.add(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas
    )
    
    print(f"   ✅ Index built: {collection.count()} notes")
    return collection

# ============================================================
# Query Interface
# ============================================================

def query_vault(collection, query: str, top_k: int = 5) -> str:
    """Retrieve top_k notes and use Gemini to answer the query."""
    if collection is None:
        return "⚠️ No vector index available. Run the script again to build it."
    
    # Embed the query
    model = SentenceTransformer('all-MiniLM-L6-v2')
    query_embedding = model.encode([query]).tolist()[0]
    
    # Retrieve similar notes
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas"]
    )
    
    if not results['documents'] or not results['documents'][0]:
        return "⚠️ No relevant notes found."
    
    # Build context from retrieved notes
    context_parts = []
    for doc, meta in zip(results['documents'][0], results['metadatas'][0]):
        context_parts.append(f"---\nFrom note: {meta['filename']}\n{doc[:1500]}\n")
    context = "\n".join(context_parts)
    
    # Prepare prompt for Gemini
    prompt = f"""You are Jarvis, a helpful assistant with access to a knowledge vault.

Here are the most relevant notes from the vault:

{context}

Based ONLY on these notes, answer the following question. If the answer is not in the notes, say so clearly.

Question: {query}

Answer:"""
    
    # Use Gemini to generate answer
    try:
        client = GeminiClient()
        answer = client.generate_content(prompt, temperature=0.3)
        return answer
    except Exception as e:
        return f"❌ Gemini error: {e}"

# ============================================================
# Main Loop
# ============================================================

def main():
    print("=" * 50)
    print("🤖 JARVIS – BrainOS Conversational Assistant")
    print("=" * 50)
    
    # Build index
    collection = build_index()
    if collection is None:
        return
    
    print("\n✅ Ready. Type your questions (or 'exit' to quit).\n")
    
    while True:
        try:
            query = input("❓ ").strip()
            if query.lower() in ('exit', 'quit', 'bye'):
                print("👋 Goodbye!")
                break
            if not query:
                continue
            
            answer = query_vault(collection, query)
            print(f"\n🤖 {answer}\n")
        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"❌ Error: {e}")

if __name__ == "__main__":
    main()