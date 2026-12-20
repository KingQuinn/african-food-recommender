# African Food Recommender

This is a web application that recommends African recipes based on the ingredients you have. It uses a retrieval-augmented generation (RAG) approach to find matching recipes and (optionally) uses Google's Gemini AI to generate personalized cooking advice.

## Project Structure

The application is split into two main parts:

### 1. Backend (`/backend`)
*   **`app.py`**: A Flask web server that handles API requests.
*   **`african_recipe_rag.py`**: The core logic. It:
    *   Loads recipes from `data/african_recipes.json`.
    *   Calculates ingredient overlaps to find the best matches.
    *   Uses Gemini AI (if an API key is provided) to generate natural language recommendations.

### 2. Frontend (`/frontend`)
*   **`index.html`**: The structure of the web page.
*   **`styles.css`**: The styling (clean, minimalist design).
*   **`script.js`**: Handles user interactions (adding ingredients, clicking search) and communicates with the backend API.

## Prerequisites

*   Python 3.8+
*   `pip` (Python package manager)

## Setup & Installation

1.  **Install Backend Dependencies**:
    ```bash
    pip install -r backend/requirements.txt
    ```

2.  **Environment Variables (Optional)**:
    If you want AI-generated text, set your Gemini API key:
    ```bash
    export GEMINI_API_KEY="your_api_key_here"
    ```
    (Without this, the app will still work but will show a standard template message instead of AI-generated advice.)

## How to Run

You need to run **two** separate terminals: one for the backend and one for the frontend.

### Terminal 1: Backend Server
This runs the API on port `5050`.

```bash
export PORT=5050
python backend/app.py
```
*You should see output indicating the server is running on http://127.0.0.1:5050*

### Terminal 2: Frontend Server
This serves the UI files.

```bash
cd frontend
python -m http.server 8000
```
*You should see output indicating "Serving HTTP on :: port 8000"*

## Usage

1.  Open your browser and go to **http://localhost:8000**.
2.  Type an ingredient (e.g., "chicken", "rice", "tomato") and press Enter or click "Add".
3.  Add as many ingredients as you like.
4.  Click **"Find Recipes"**.
5.  The app will show you:
    *   Top matching recipes with match percentage.
    *   A recommendation explaining what you can cook.
