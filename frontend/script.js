const API_URL = '';
let ingredients = [];
const ingredientInput = document.getElementById('ingredientInput');
const addButton = document.getElementById('addButton');
const searchButton = document.getElementById('searchButton');
const ingredientsList = document.getElementById('ingredientsList');
const loading = document.getElementById('loading');
const results = document.getElementById('results');
const errorMessage = document.getElementById('errorMessage');
const recipeMatches = document.getElementById('recipeMatches');
const aiRecommendation = document.getElementById('aiRecommendation');
addButton.addEventListener('click', addIngredient);
ingredientInput.addEventListener('keypress', (e) => { if (e.key === 'Enter') addIngredient(); });
searchButton.addEventListener('click', searchRecipes);
function addIngredient() {
    const ingredient = ingredientInput.value.trim().toLowerCase();
    if (!ingredient) return;
    if (ingredients.includes(ingredient)) {
        showError('Ingredient already added!');
        return;
    }
    ingredients.push(ingredient);
    ingredientInput.value = '';
    updateIngredientsList();
    updateSearchButton();
    hideError();
}
function removeIngredient(index) {
    ingredients.splice(index, 1);
    updateIngredientsList();
    updateSearchButton();
}
function updateIngredientsList() {
    if (ingredients.length === 0) {
        ingredientsList.innerHTML = '<div class="empty-state">No ingredients added yet</div>';
        return;
    }
    ingredientsList.innerHTML = ingredients.map((ing, index) => `
        <div class="ingredient-tag">
            <span>${ing}</span>
            <button class="remove-btn" onclick="removeIngredient(${index})">×</button>
        </div>
    `).join('');
}
function updateSearchButton() {
    searchButton.disabled = ingredients.length === 0;
}
async function searchRecipes() {
    results.style.display = 'none';
    errorMessage.style.display = 'none';
    loading.style.display = 'block';
    try {
        const response = await fetch(`${API_URL}/api/recommend`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ingredients })
        });
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'Failed to get recommendations');
        }
        displayResults(data);
    } catch (error) {
        showError(`Error: ${error.message}`);
    } finally {
        loading.style.display = 'none';
    }
}
function displayResults(data) {
    recipeMatches.innerHTML = data.recipes.map(recipe => `
        <div class="recipe-card">
            <h3>${recipe.name}</h3>
            <p>Match: ${recipe.matched_ingredients}/${recipe.total_ingredients} ingredients (${recipe.match_percentage}%)</p>
            <div class="match-bar">
                <div class="match-fill" style="width: ${recipe.match_percentage}%"></div>
            </div>
        </div>
    `).join('');
    aiRecommendation.textContent = data.recommendation;
    results.style.display = 'block';
}
function showError(message) {
    errorMessage.textContent = message;
    errorMessage.style.display = 'block';
}
function hideError() {
    errorMessage.style.display = 'none';
}
window.removeIngredient = removeIngredient;
