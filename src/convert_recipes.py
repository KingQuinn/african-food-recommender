"""
Convert your scraped recipes to the format needed for the new RAG system.
Run this to transform data/african_recipes.json -> recipes.json
"""

import json
import re

def clean_ingredient(ingredient_text):
    """
    Clean ingredient text to extract just the ingredient name.
    Example: "2 cups rice" -> "rice"
    """
    # Remove quantities at the start (numbers, fractions, measurements)
    patterns_to_remove = [
        r'^\d+[\s/]*\d*\s*',  # Remove leading numbers and fractions
        r'^\d+\.?\d*\s*',     # Remove decimals
        r'\b(cup|cups|tbsp|tablespoon|tablespoons|tsp|teaspoon|teaspoons|oz|ounce|ounces|lb|lbs|pound|pounds|g|grams|kg|ml|l|liter|liters)\b\s*',
        r'\b(of|to|for)\b\s*',
    ]
    
    cleaned = ingredient_text.lower().strip()
    for pattern in patterns_to_remove:
        cleaned = re.sub(pattern, '', cleaned, flags=re.IGNORECASE)
    
    # Remove parenthetical notes like "(optional)"
    cleaned = re.sub(r'\([^)]*\)', '', cleaned)
    
    # Remove extra whitespace
    cleaned = ' '.join(cleaned.split()).strip()
    
    # Remove leading/trailing punctuation
    cleaned = cleaned.strip('.,;:')
    
    return cleaned if cleaned else ingredient_text

def convert_recipes():
    """
    Convert scraped recipes to the new format.
    """
    print("Loading your scraped recipes...")
    with open("data/african_recipes.json", "r", encoding="utf-8") as f:
        scraped_recipes = json.load(f)
    
    print(f"Found {len(scraped_recipes)} recipes")
    
    converted_recipes = []
    
    for recipe in scraped_recipes:
        # Clean and simplify ingredients
        cleaned_ingredients = []
        for ing in recipe.get('ingredients', []):
            cleaned = clean_ingredient(ing)
            if cleaned and len(cleaned) > 2:  # Skip very short results
                cleaned_ingredients.append(cleaned)
        
        # Combine steps into instructions string
        steps = recipe.get('steps', [])
        if isinstance(steps, list):
            instructions = ' '.join([f"Step {i+1}: {step}" for i, step in enumerate(steps)])
        else:
            instructions = str(steps)
        
        # Create new format
        converted = {
            "name": recipe.get('dish_name', 'Unknown Recipe'),
            "country": "West Africa",  # Based on your scraping source
            "ingredients": cleaned_ingredients,
            "instructions": instructions
        }
        
        converted_recipes.append(converted)
        
        print(f"✓ Converted: {converted['name']}")
        print(f"  Original ingredients: {len(recipe.get('ingredients', []))}")
        print(f"  Cleaned ingredients: {len(cleaned_ingredients)}")
        if cleaned_ingredients[:3]:
            print(f"  Sample: {cleaned_ingredients[:3]}")
        print()
    
    # Save to new format
    print(f"\nSaving {len(converted_recipes)} recipes to recipes.json...")
    with open("recipes.json", "w", encoding="utf-8") as f:
        json.dump(converted_recipes, f, indent=2, ensure_ascii=False)
    
    print("✅ Conversion complete!")
    print(f"\nNext steps:")
    print("1. Review recipes.json and clean up ingredient names if needed")
    print("2. Set your GEMINI_API_KEY: export GEMINI_API_KEY='your-key'")
    print("3. Run: python app.py")
    print("4. Open: http://localhost:5000")
    
    return converted_recipes

if __name__ == "__main__":
    convert_recipes()