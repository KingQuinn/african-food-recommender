def names(resp):
    return [r["name"].lower() for r in resp.get_json()["results"]]


def test_index_and_health(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/health").get_json()["status"] == "ok"
    resp = client.get("/")
    assert "Content-Security-Policy" in resp.headers


def test_meta(client):
    meta = client.get("/api/meta").get_json()
    assert meta["count"] > 100
    assert meta["ai_enabled"] is False
    assert {s["site"] for s in meta["sources"]} >= {"Wikibooks Cookbook"}


def test_recommend_quality(client):
    resp = client.post("/api/recommend", json={"ingredients": ["spinach", "palm oil", "crayfish"]})
    top = " ".join(names(resp)[:5])
    assert any(word in top for word in ("efo", "spinach", "egusi", "greens", "vegetable soup"))

    resp = client.post("/api/recommend", json={"ingredients": ["lamb", "prunes"]})
    assert "prune" in names(resp)[0]


def test_every_result_cites_its_source(client):
    data = client.post("/api/recommend", json={"ingredients": ["rice", "tomato", "onion"]}).get_json()
    assert data["results"]
    for r in data["results"]:
        assert r["source"]["url"].startswith("http")
        assert r["source"]["site"]
        assert set(r["have"]) | {s["need"] for s in r["swaps"]} | set(r["missing"])


def test_filters(client):
    data = client.post("/api/recommend", json={"ingredients": ["chicken"], "region": "North Africa"}).get_json()
    assert data["results"] and all(r["region"] == "North Africa" for r in data["results"])
    data = client.post("/api/recommend", json={"ingredients": ["rice"], "max_missing": 2}).get_json()
    assert all(len(r["missing"]) <= 2 for r in data["results"])


def test_needs_an_ingredient(client):
    assert client.post("/api/recommend", json={"ingredients": []}).status_code == 400


def test_diet_filter(client):
    data = client.post("/api/recommend", json={"ingredients": ["beans", "onion"], "diet": "vegetarian"}).get_json()
    assert data["results"] and all("vegetarian" in r["diet"] for r in data["results"])


def test_validation(client):
    for bad in ["nope", {"ingredients": "rice"}, {"ingredients": [1, 2]}, {"ingredients": ["x"] * 21},
                {"ingredients": []}, {"ingredients": ["rice"], "limit": 500}]:
        resp = client.post("/api/recommend", json=bad)
        assert resp.status_code == 400, bad
        assert "error" in resp.get_json()


def test_tips_without_key(client):
    rid = client.post("/api/recommend", json={"ingredients": ["rice"]}).get_json()["results"][0]["id"]
    resp = client.post("/api/tips", json={"ingredients": ["rice"], "recipe_ids": [rid]})
    assert resp.status_code == 503
    assert client.post("/api/tips", json={"ingredients": ["rice"], "recipe_ids": ["nope"]}).status_code == 400
