import os
from dotenv import load_dotenv
import google.generativeai as genai

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
genai.configure(api_key=api_key)

try:
    # Use one of the available models from the list
    model = genai.GenerativeModel("models/gemini-pro-latest")
    response = model.generate_content("Hello, can you recommend some west african food?")
    print("\nResponse:")
    print(response.text)
except Exception as e:
    print(f"\nError: {e}")
