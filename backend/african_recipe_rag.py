import json
import os
from typing import List, Dict, Tuple
import re
import google.generativeai as genai

class AfricanRecipeRAG:
    def __init__(self, recipes_path: str, api_key: str | None = None):
        self.recipes_path = recipes_path
        with open(recipes_path, "r", encoding="utf-8") as f:
            self.recipes = json.load(f)
        self.llm = None
        key = api_key or os.getenv("GEMINI_API_KEY")
        if key:
            try:
                genai.configure(api_key=key)
                model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
                self.llm = genai.GenerativeModel(model)
            except Exception:
                self.llm = None

    def _normalize(self, text: str) -> str:
        t = text.lower()
        t = re.sub(r"\d+[\s/]*\d*\s*", "", t)
        t = re.sub(r"\b(cup|cups|tbsp|tsp|oz|lb|g|kg|ml|of|to|for)\b", "", t)
        t = re.sub(r"\([^)]*\)", "", t)
        return " ".join(t.split()).strip(".,;: ")

    def _overlap(self, user_ings: List[str], recipe_ings: List[str]) -> Tuple[float, int]:
        u = set(self._normalize(x) for x in user_ings)
        r = set(self._normalize(x) for x in recipe_ings)
        exact = u.intersection(r)
        partial = 0
        for ui in u:
            if ui in exact:
                continue
            for ri in r:
                if ri in exact:
                    continue
                if ui in ri or ri in ui:
                    partial += 1
                    break
        total = len(exact) + partial
        ratio = total / len(r) if r else 0.0
        return ratio, total

    def retrieve_recipes(self, ingredients: List[str], top_k: int = 5) -> List[Dict]:
        scored = []
        for recipe in self.recipes:
            r_ings = recipe.get("ingredients", [])
            ratio, matched = self._overlap(ingredients, r_ings)
            scored.append(
                {
                    "recipe": {
                        "name": recipe.get("name") or recipe.get("dish_name"),
                        "ingredients": r_ings,
                        "instructions": recipe.get("instructions") or " ".join(recipe.get("steps", [])),
                    },
                    "overlap_ratio": ratio,
                    "matched_ingredients": matched,
                    "total_ingredients": len(r_ings),
                    "hybrid_score": ratio,
                }
            )
        scored.sort(key=lambda x: x["hybrid_score"], reverse=True)
        filtered = [x for x in scored if x["overlap_ratio"] >= 0.3 or x["matched_ingredients"] >= 3]
        if not filtered:
            filtered = scored[:top_k]
        return filtered[:top_k]

    def generate_recommendation(self, ingredients: List[str], top_k: int = 3) -> str:
        results = self.retrieve_recipes(ingredients, top_k)
        if not results:
            return "No matching recipes found."
        context = []
        for i, item in enumerate(results, 1):
            r = item["recipe"]
            context.append(
                f"Recipe {i}: {r['name']}\nIngredients: {', '.join(r['ingredients'][:10])}\nMatch: {item['matched_ingredients']}/{item['total_ingredients']} ({item['overlap_ratio']*100:.1f}%)"
            )
        base = "Here are African recipes you can make:\n\n" + "\n\n".join(context)
        if self.llm:
            prompt = (
                "You are an expert in African cuisine.\n"
                f"User ingredients: {', '.join(ingredients)}\n\n"
                "Based on these recipes, recommend dishes they can make:\n\n"
                f"{base}\n\n"
                "For each recommendation:\n"
                "1) Explain why it matches\n"
                "2) List missing ingredients\n"
                "3) Give cooking tips\n"
                "IMPORTANT: Do not use asterisks (*) or markdown formatting. Use plain text only.\n"
            )
            try:
                resp = self.llm.generate_content(prompt)
                text = getattr(resp, "text", base)
                return text.replace("*", "")
            except Exception:
                return base
        return base
