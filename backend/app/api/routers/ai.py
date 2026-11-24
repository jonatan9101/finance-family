from fastapi import APIRouter, Depends, HTTPException
from backend.app.api.dependencies import get_container_dep, get_current_user_id
from backend.app.api.schemas import (
    AskQuestionApiRequest,
    AskQuestionApiResponse,
    CitationApiResponse,
)
from backend.app.application.use_cases.exceptions import (
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.application.use_cases.questions.answer_question_dto import AnswerQuestionRequest
from backend.app.bootstrap import AppContainer
from backend.app.infrastructure.ai.exceptions import (
    LLMAuthenticationException,
    LLMException,
    LLMRateLimitException,
    LLMTimeoutException,
)

router = APIRouter(prefix="/api/households/{household_id}/ai", tags=["AI"])


@router.post("/ask", response_model=AskQuestionApiResponse)
async def ask_question(
    household_id: str,
    req_body: AskQuestionApiRequest,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> AskQuestionApiResponse:
    req = AnswerQuestionRequest(
        household_id=household_id,
        user_id=user_id,
        question=req_body.question,
        top_k=req_body.top_k,
    )
    try:
        res = await container.answer_question_uc.execute(req)
        citations = [
            CitationApiResponse(
                chunk_id=c.chunk_id,
                source_item_id=c.source_item_id,
                title_or_sender=c.title_or_sender,
                date_or_time=c.date_or_time,
                snippet=c.snippet,
                formatted_citation=c.formatted_citation,
            )
            for c in res.citations
        ]
        return AskQuestionApiResponse(
            household_id=res.household_id,
            question=res.question,
            query_type=res.query_type,
            answer=res.answer,
            has_sufficient_evidence=res.has_sufficient_evidence,
            citations=citations,
            sql_data=res.sql_data,
        )
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No autorizado para realizar consultas en este hogar")
    except LLMRateLimitException:
        raise HTTPException(
            status_code=429,
            detail="Límite de cuota o velocidad de Gemini excedido (429). Espera unos segundos o verifica tu cuota en Google AI Studio.",
        )
    except LLMAuthenticationException:
        raise HTTPException(status_code=401, detail="API Key del proveedor LLM inválida o no autorizada.")
    except LLMTimeoutException:
        raise HTTPException(status_code=504, detail="Tiempo de espera agotado al consultar el proveedor LLM.")
    except LLMException as exc:
        raise HTTPException(status_code=502, detail=f"Error del proveedor LLM: {str(exc)}")
