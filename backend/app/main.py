from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from backend.app.api.routers import ai, health, households, imports, movements
from backend.app.domain.shared.exceptions import InvariantViolationException

app = FastAPI(
    title="Finance Family MVP",
    description="Backend API para gestión financiera familiar con extracción IA y RAG híbrido.",
    version="1.0.0",
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Exception handlers
@app.exception_handler(InvariantViolationException)
async def invariant_violation_handler(request: Request, exc: InvariantViolationException):
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": str(exc), "error_type": "invariant_violation"},
    )

# Include Routers
app.include_router(health.router)
app.include_router(households.router)
app.include_router(imports.router)
app.include_router(movements.router)
app.include_router(ai.router)
