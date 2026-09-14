from fastapi import FastAPI

from app.routers import recommendations, restaurants, reviews, social, users

app = FastAPI(title="food_gram")

app.include_router(users.router)
app.include_router(restaurants.router)
app.include_router(reviews.router)
app.include_router(social.router)
app.include_router(recommendations.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
