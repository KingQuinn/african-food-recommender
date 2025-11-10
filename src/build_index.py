import json
import os
from typing import List
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
try:
    # Newer LangChain versions split text splitters into a separate package
    from langchain_text_splitters import RecursiveCharacterTextSplitter
except ImportError:
    # Fallback for older versions
    from langchain.text_splitter import RecursiveCharacterTextSplitter

DATA_PATH = "data/african_recipes.json"
INDEX_DIR = "faiss_index"


def load_recipes(path: str) -> List[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_documents(recipes: List[dict]):
    docs = []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=600,
        chunk_overlap=80,
        separators=["\n\n", "\n", ". ", ", ", " "]
    )
    for r in recipes:
        title = r.get("dish_name", "Unknown")
        ings = r.get("ingredients", [])
        steps = r.get("steps", [])
        source = r.get("source", "Unknown")
        # Build a coherent content string
        content = (
            f"Dish: {title}\n"
            f"Ingredients: {', '.join(ings)}\n"
            f"Instructions: {' '.join(steps)}\n"
        )
        chunks = splitter.create_documents([content])
        for c in chunks:
            c.metadata.update({
                "dish_name": title,
                "ingredients": ings,
                "source": source,
            })
        docs.extend(chunks)
    return docs


def build_index():
    print(f"Loading recipes from {DATA_PATH}...")
    recipes = load_recipes(DATA_PATH)
    print(f"Loaded {len(recipes)} recipes")
    print("Chunking documents...")
    docs = build_documents(recipes)
    print(f"Created {len(docs)} chunks")
    print("Initializing embeddings...")
    embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    print("Building FAISS index...")
    vs = FAISS.from_documents(docs, embeddings)
    os.makedirs(INDEX_DIR, exist_ok=True)
    print(f"Saving index to {INDEX_DIR}...")
    vs.save_local(INDEX_DIR)
    print("Done.")


if __name__ == "__main__":
    build_index()