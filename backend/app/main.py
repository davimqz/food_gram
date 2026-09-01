from fastapi import FastAPI

app = FastAPI(title="food_gram")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
