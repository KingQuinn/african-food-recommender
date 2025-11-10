"""
Hybrid Recipe RAG System - Uses your existing FAISS setup + adds ingredient matching

This version keeps your FAISS vector store but adds the critical ingredient overlap scoring.
"""

import json
import os
import argparse
from typing import List, Dict, Tuple, Set
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
import google.generativeai as genai

load_dotenv()

class HybridRecipeRAG:
    """
    Combines your FAISS semantic search with ingredient overlap scoring.
    """
    
    def __init__(self, recipes_file: str = "data/african_recipes.json", 
                faiss_index: str = "faiss_index"):
        """
        Initialize with your existing data and FAISS index.
        """
        # Load recipes
        with open(recipes_file, 'r', encoding='utf-8') as f:
            self.recipes = json.load(f)
        
        # Load FAISS vector store
        embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
        self.vectorstore = FAISS.load_local(
            faiss_index, embeddings, allow_dangerous_deserialization=True
        )
        
        # Configure Gemini for generation using .env
        api_key = os.getenv("GEMINI_API_KEY")
        if api_key:
            genai.configure(api_key=api_key)
            # Try explicit model from env or sensible defaults, otherwise discover
            preferred = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-preview-05-20")
            self.llm = None
            try:
                self.llm = genai.GenerativeModel(preferred)
            except Exception as e:
                print(f"Warning: Failed to initialize LLM '{preferred}': {e}")
                # Discover available models that support generateContent
                try:
                    available = genai.list_models()
                    candidates = [
                        m.name for m in available
                        if getattr(m, "supported_generation_methods", None)
                        and "generateContent" in m.supported_generation_methods
                    ]
                    # Prefer flash/pro variants if present
                    fallback = None
                    for name in candidates:
                        if "1.5" in name and ("flash" in name or "pro" in name):
                            fallback = name
                            break
                    if fallback is None and candidates:
                        fallback = candidates[0]
                    if fallback:
                        print(f"Info: Falling back to supported model '{fallback}'")
                        self.llm = genai.GenerativeModel(fallback)
                except Exception as e2:
                    print(f"Warning: Could not discover Gemini models: {e2}")
        else:
            self.llm = None
            print("Warning: No GEMINI_API_KEY found in environment. LLM generation disabled.")
    
    def _normalize_ingredient(self, ingredient: str) -> str:
        """Normalize ingredient name for matching."""
        # Remove quantities and common words
        import re
        text = ingredient.lower()
        # Remove numbers, measurements
        text = re.sub(r'\d+[\s/]*\d*\s*', '', text)
        text = re.sub(r'\b(cup|cups|tbsp|tsp|oz|lb|g|kg|ml|of|to|for)\b', '', text, flags=re.IGNORECASE)
        # Remove parenthetical
        text = re.sub(r'\([^)]*\)', '', text)
        return ' '.join(text.split()).strip('.,;: ')
    
    def _calculate_ingredient_overlap(self, user_ingredients: List[str], 
                                    recipe_ingredients: List[str]) -> Tuple[float, int]:
        """
        Calculate ingredient overlap between user input and recipe.
        Returns: (overlap_ratio, matched_count)
        """
        # Normalize ingredients
        user_set = set(self._normalize_ingredient(ing) for ing in user_ingredients)
        recipe_set = set(self._normalize_ingredient(ing) for ing in recipe_ingredients)
        
        # Exact matches
        exact_matches = user_set.intersection(recipe_set)
        
        # Partial matches (e.g., "chicken" in "chicken breast")
        partial_matches = 0
        for user_ing in user_set:
            if user_ing in exact_matches:
                continue
            for recipe_ing in recipe_set:
                if recipe_ing in exact_matches:
                    continue
                if user_ing in recipe_ing or recipe_ing in user_ing:
                    partial_matches += 1
                    break
        
        total_matches = len(exact_matches) + partial_matches
        overlap_ratio = total_matches / len(recipe_set) if recipe_set else 0
        
        return overlap_ratio, total_matches
    
    def retrieve_recipes(self, user_ingredients: List[str], top_k: int = 5) -> List[Dict]:
        """
        Hybrid retrieval: Semantic similarity + ingredient overlap.
        """
        # Step 1: Get semantic results from FAISS
        query = f"Recipes using ingredients: {', '.join(user_ingredients)}"
        semantic_results = self.vectorstore.similarity_search_with_score(query, k=top_k * 2)
        
        # Step 2: Score by ingredient overlap
        scored_recipes = []
        seen_dishes = set()
        
        for doc, semantic_score in semantic_results:
            dish_name = doc.metadata.get('dish_name', 'Unknown')
            
            # Skip duplicates
            if dish_name in seen_dishes:
                continue
            seen_dishes.add(dish_name)
            
            # Find the full recipe
            recipe = next((r for r in self.recipes if r['dish_name'] == dish_name), None)
            if not recipe:
                continue
            
            # Calculate ingredient overlap
            overlap_ratio, matched_count = self._calculate_ingredient_overlap(
                user_ingredients, recipe.get('ingredients', [])
            )
            
            # Hybrid score: 40% semantic + 60% overlap
            # Note: FAISS score is distance (lower is better), so invert it
            # Normalize to 0-1 range (assuming max distance ~2.0)
            normalized_semantic = max(0, 1 - (semantic_score / 2.0))
            hybrid_score = (0.4 * normalized_semantic) + (0.6 * overlap_ratio)
            
            scored_recipes.append({
                'recipe': recipe,
                'semantic_score': semantic_score,
                'overlap_ratio': overlap_ratio,
                'matched_ingredients': matched_count,
                'total_ingredients': len(recipe.get('ingredients', [])),
                'hybrid_score': hybrid_score,
                'content': doc.page_content
            })
        
        # Sort by hybrid score
        scored_recipes.sort(key=lambda x: x['hybrid_score'], reverse=True)
        
        # Filter: keep only reasonable matches (30%+ overlap or 3+ ingredients)
        filtered = [
            r for r in scored_recipes 
            if r['overlap_ratio'] >= 0.3 or r['matched_ingredients'] >= 3
        ]
        
        # If nothing passes filter, return top results anyway
        if not filtered:
            filtered = scored_recipes[:top_k]
        
        return filtered[:top_k]
    
    def generate_recommendation(self, user_ingredients: List[str], top_k: int = 3) -> str:
        """
        Generate AI recommendation using retrieved recipes.
        """
        # Retrieve recipes
        results = self.retrieve_recipes(user_ingredients, top_k)
        
        if not results:
            return "Sorry, couldn't find recipes matching your ingredients."
        
        # Build context
        context = "Here are African recipes you can make:\n\n"
        for i, item in enumerate(results, 1):
            recipe = item['recipe']
            context += f"Recipe {i}: {recipe['dish_name']}\n"
            context += f"Ingredients: {', '.join(recipe['ingredients'][:10])}\n"
            context += f"Match: {item['matched_ingredients']}/{item['total_ingredients']} ingredients ({item['overlap_ratio']*100:.1f}%)\n\n"
        
        # Generate with LLM if available
        if self.llm:
            prompt = f"""You are an expert in African cuisine. A user has these ingredients:
{', '.join(user_ingredients)}

Based on these recipes, recommend dishes they can make:

{context}

For each recommendation:
1. Explain why it matches their ingredients
2. List missing ingredients (if any)
3. Give cooking tips
"""
            try:
                response = self.llm.generate_content(prompt)
                return response.text
            except Exception as e:
                print(f"LLM generation failed: {e}")
                # Attempt one-time fallback to a supported model and retry
                try:
                    available = genai.list_models()
                    candidates = [
                        m.name for m in available
                        if getattr(m, "supported_generation_methods", None)
                        and "generateContent" in m.supported_generation_methods
                    ]
                    # Prefer 2.5 flash, then 1.5 pro/flash
                    preferred_order = [
                        "gemini-2.5-flash",
                        "gemini-1.5-pro",
                        "gemini-1.5-flash",
                    ]
                    fallback = None
                    for p in preferred_order:
                        for name in candidates:
                            if p in name:
                                fallback = name
                                break
                        if fallback:
                            break
                    if fallback is None and candidates:
                        fallback = candidates[0]
                    if fallback:
                        print(f"Retrying LLM with model: {fallback}")
                        self.llm = genai.GenerativeModel(fallback)
                        response = self.llm.generate_content(prompt)
                        return response.text if hasattr(response, "text") else str(response)
                except Exception as e2:
                    print(f"LLM retry failed: {e2}")
                return context
        else:
            return context


def main():
    parser = argparse.ArgumentParser(description="Hybrid Recipe RAG: semantic + ingredient overlap")
    parser.add_argument(
        "--ingredients",
        type=str,
        help="Comma-separated list of ingredients (e.g., 'rice,tomatoes,onions')",
    )
    parser.add_argument(
        "--top_k",
        type=int,
        default=3,
        help="Number of top recipes to include in the recommendation",
    )
    parser.add_argument(
        "--recipes_file",
        type=str,
        default="data/african_recipes.json",
        help="Path to the recipes JSON file",
    )
    parser.add_argument(
        "--faiss_index",
        type=str,
        default="faiss_index",
        help="Directory of the persisted FAISS index",
    )

    args = parser.parse_args()

    print("Initializing Hybrid Recipe RAG System...")
    rag = HybridRecipeRAG(recipes_file=args.recipes_file, faiss_index=args.faiss_index)

    if args.ingredients and args.ingredients.strip():
        user_ingredients = [x.strip() for x in args.ingredients.split(",") if x.strip()]
    else:
        print("Enter your ingredients (comma-separated):")
        raw = input("> ").strip()
        user_ingredients = [x.strip() for x in raw.split(",") if x.strip()]

    print(f"\nUser has: {', '.join(user_ingredients)}\n")
    print("=" * 60)

    recommendation = rag.generate_recommendation(user_ingredients, top_k=args.top_k)
    print(recommendation)


if __name__ == "__main__":
    main()