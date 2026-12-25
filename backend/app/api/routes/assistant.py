from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.rate_limit import enforce_assistant_rate_limit
from app.models.user import User
from app.schemas.assistant import (
    AssistantChatRequest,
    AssistantChatResponse,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationSummary,
    ConversationUpdate,
)
from app.services.assistant_service import (
    ConversationNotFoundError,
    InvalidConversationInputError,
    chat_with_assistant,
    create_user_conversation,
    delete_user_conversation,
    get_user_conversation_detail,
    list_user_conversations,
    rename_user_conversation,
)
from app.services.gemini_service import (
    GeminiConfigurationError,
    GeminiEmptyResponseError,
    GeminiModelUnavailableError,
    GeminiRateLimitError,
    GeminiService,
    GeminiTimeoutError,
    GeminiUnavailableError,
)

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_gemini_service() -> GeminiService:
    return GeminiService()


def _conversation_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Conversation not found",
    )


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    return list_user_conversations(db, user_id=current_user.id)


@router.post(
    "/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    payload: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    try:
        return create_user_conversation(
            db,
            user_id=current_user.id,
            title=payload.title,
        )
    except InvalidConversationInputError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create conversation",
        ) from None


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
)
def get_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    try:
        return get_user_conversation_detail(
            db,
            user_id=current_user.id,
            conversation_id=conversation_id,
        )
    except ConversationNotFoundError:
        raise _conversation_not_found() from None


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationSummary,
)
def rename_conversation(
    conversation_id: int,
    payload: ConversationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    try:
        return rename_user_conversation(
            db,
            user_id=current_user.id,
            conversation_id=conversation_id,
            title=payload.title,
        )
    except ConversationNotFoundError:
        raise _conversation_not_found() from None
    except InvalidConversationInputError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update conversation",
        ) from None


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    try:
        delete_user_conversation(
            db,
            user_id=current_user.id,
            conversation_id=conversation_id,
        )
    except ConversationNotFoundError:
        raise _conversation_not_found() from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete conversation",
        ) from None


@router.post("/chat", response_model=AssistantChatResponse)
def chat(
    payload: AssistantChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    gemini: GeminiService = Depends(get_gemini_service),
) -> AssistantChatResponse:
    enforce_assistant_rate_limit(current_user.id, request)
    try:
        return chat_with_assistant(
            db,
            user_id=current_user.id,
            message=payload.message,
            conversation_id=payload.conversation_id,
            gemini=gemini,
        )
    except ConversationNotFoundError:
        raise _conversation_not_found() from None
    except InvalidConversationInputError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    except GeminiConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is not configured on the server.",
        ) from None
    except GeminiModelUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI model is invalid or unavailable on the server.",
        ) from None
    except GeminiRateLimitError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI provider rate limit exceeded. Please try again shortly.",
        ) from None
    except GeminiTimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI provider request timed out. Please retry.",
        ) from None
    except GeminiEmptyResponseError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI provider returned an empty or blocked response.",
        ) from None
    except GeminiUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI provider is temporarily unavailable.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save conversation messages.",
        ) from None
