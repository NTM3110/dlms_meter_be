from fastapi import FastAPI
from app.db import engine, Base
from api import settings_api, data_api

app = FastAPI(title="DLMS Config API")

# Create database tables
Base.metadata.create_all(bind=engine)

app.include_router(settings_api.router, prefix="/api")
app.include_router(data_api.router, prefix="/api")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)
