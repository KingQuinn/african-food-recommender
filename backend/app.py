from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
import os
from african_recipe_rag import AfricanRecipeRAG

load_dotenv()

app = Flask(__name__, static_folder="static", static_url_path="")
CORS(app)

rag_system = None

def get_rag_system():
    global rag_system
    if rag_system is None:
        recipes_path = os.getenv("RECIPES_PATH") or os.path.join(os.path.dirname(__file__), "..", "recipes.json")
        api_key = os.getenv("GEMINI_API_KEY")
        rag_system = AfricanRecipeRAG(recipes_path, api_key)
    return rag_system

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "message": "African Recipe API is running"})

@app.route("/api/recommend", methods=["POST"])
def recommend():
    try:
        data = request.get_json()
        if not data or "ingredients" not in data:
            return jsonify({"success": False, "error": "Missing 'ingredients' field"}), 400
        ingredients = [x.strip() for x in data.get("ingredients", []) if str(x).strip()]
        if not ingredients:
            return jsonify({"success": False, "error": "Please provide at least one ingredient"}), 400
        rag = get_rag_system()
        recommendation = rag.generate_recommendation(ingredients, top_k=3)
        retrieved = rag.retrieve_recipes(ingredients, top_k=3)
        recipes = [
            {
                "name": r["recipe"].get("name"),
                "match_percentage": round(r["overlap_ratio"] * 100, 1),
                "matched_ingredients": r["matched_ingredients"],
                "total_ingredients": len(r["recipe"].get("ingredients", [])),
                "ingredients": r["recipe"].get("ingredients", []),
                "instructions": r["recipe"].get("instructions", "")
            }
            for r in retrieved
        ]
        return jsonify({"success": True, "ingredients": ingredients, "recommendation": recommendation, "recipes": recipes})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/")
def home():
    return app.send_static_file("index.html")

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(debug=True, host="0.0.0.0", port=port)
