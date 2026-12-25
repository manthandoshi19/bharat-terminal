from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import ownership
from app.db.transaction import session_transaction
from app.models.ai_conversation import AIConversation, AIMessage
from app.models.enums import MessageRole
from app.schemas.assistant import (
    AIMessageResponse,
    AssistantChatResponse,
    ConversationDetailResponse,
    ConversationSummary,
)
from app.services.assistant_context_service import (
    SYSTEM_INSTRUCTION,
    build_financial_context,
)
from app.services.gemini_service import GeminiService

_MAX_TITLE_LENGTH = 160
_MAX_HISTORY_MESSAGES = 8


class ConversationNotFoundError(Exception):
    """Raised when a conversation is missing or not owned by the user."""


class InvalidConversationInputError(ValueError):
    """Raised when conversation title or chat message validation fails."""


def _normalize_title(title: str) -> str:
    if not isinstance(title, str):
        raise InvalidConversationInputError("Conversation title must be a string")
    cleaned = title.strip()
    if not cleaned:
        raise InvalidConversationInputError("Conversation title must not be blank")
    if len(cleaned) > _MAX_TITLE_LENGTH:
        raise InvalidConversationInputError(
            f"Conversation title must be at most {_MAX_TITLE_LENGTH} characters"
        )
    return cleaned


def _derive_title_from_message(message: str) -> str:
    single_line = " ".join(message.split())
    if len(single_line) <= 72:
        return single_line
    return f"{single_line[:69]}..."


def list_user_conversations(
    db: Session,
    *,
    user_id: int,
) -> list[ConversationSummary]:
    rows = db.execute(
        select(AIConversation, func.count(AIMessage.id))
        .outerjoin(AIMessage, AIMessage.conversation_id == AIConversation.id)
        .where(AIConversation.user_id == user_id)
        .group_by(AIConversation.id)
        .order_by(AIConversation.updated_at.desc(), AIConversation.id.desc())
    ).all()
    return [
        ConversationSummary(
            id=conv.id,
            title=conv.title,
            message_count=int(msg_count),
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv, msg_count in rows
    ]


def create_user_conversation(
    db: Session,
    *,
    user_id: int,
    title: str,
) -> ConversationSummary:
    normalized_title = _normalize_title(title)
    conversation = AIConversation(user_id=user_id, title=normalized_title)
    with session_transaction(db):
        db.add(conversation)
        db.flush()
        summary = ConversationSummary(
            id=conversation.id,
            title=conversation.title,
            message_count=0,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )
    return summary


def get_user_conversation_detail(
    db: Session,
    *,
    user_id: int,
    conversation_id: int,
) -> ConversationDetailResponse:
    conversation = ownership.get_ai_conversation(db, user_id, conversation_id)
    if conversation is None:
        raise ConversationNotFoundError
    messages = ownership.list_ai_messages(db, user_id, conversation_id)
    return ConversationDetailResponse(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[AIMessageResponse.model_validate(msg) for msg in messages],
    )


def rename_user_conversation(
    db: Session,
    *,
    user_id: int,
    conversation_id: int,
    title: str,
) -> ConversationSummary:
    normalized_title = _normalize_title(title)
    conversation = ownership.get_ai_conversation(db, user_id, conversation_id)
    if conversation is None:
        raise ConversationNotFoundError

    with session_transaction(db):
        conversation.title = normalized_title
        db.flush()
        msg_count = int(
            db.scalar(
                select(func.count(AIMessage.id)).where(
                    AIMessage.conversation_id == conversation.id
                )
            )
            or 0
        )
        summary = ConversationSummary(
            id=conversation.id,
            title=conversation.title,
            message_count=msg_count,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )
    return summary


def delete_user_conversation(
    db: Session,
    *,
    user_id: int,
    conversation_id: int,
) -> None:
    conversation = ownership.get_ai_conversation(db, user_id, conversation_id)
    if conversation is None:
        raise ConversationNotFoundError
    with session_transaction(db):
        db.delete(conversation)


def _build_full_prompt(
    *,
    context_text: str,
    prior_messages: list[AIMessage],
    user_message: str,
) -> str:
    parts = [context_text]
    if prior_messages:
        history_lines = ["Recent Conversation History:"]
        for msg in prior_messages[-_MAX_HISTORY_MESSAGES:]:
            speaker = "User" if msg.role == MessageRole.USER else "Assistant"
            history_lines.append(f"{speaker}: {msg.content}")
        parts.append("\n".join(history_lines))
    parts.append(f"User Question:\n{user_message}")
    return "\n\n".join(parts)


def chat_with_assistant(
    db: Session,
    *,
    user_id: int,
    message: str,
    conversation_id: int | None,
    gemini: GeminiService,
) -> AssistantChatResponse:
    cleaned_message = (message or "").strip()
    if not cleaned_message:
        raise InvalidConversationInputError("Message must not be blank")

    prior_messages: list[AIMessage] = []
    if conversation_id is not None:
        existing = ownership.get_ai_conversation(db, user_id, conversation_id)
        if existing is None:
            raise ConversationNotFoundError
        prior_messages = ownership.list_ai_messages(db, user_id, conversation_id)

    grounded = build_financial_context(db, prompt=cleaned_message)
    full_prompt = _build_full_prompt(
        context_text=grounded.text,
        prior_messages=prior_messages,
        user_message=cleaned_message,
    )

    # End the read transaction before calling the external Gemini API so no
    # SQLite lock/transaction is held during network I/O.
    db.rollback()

    assistant_reply = gemini.generate_text(
        full_prompt,
        system_instruction=SYSTEM_INSTRUCTION,
    )

    with session_transaction(db):
        if conversation_id is None:
            conversation = AIConversation(
                user_id=user_id,
                title=_derive_title_from_message(cleaned_message),
            )
            db.add(conversation)
            db.flush()
        else:
            conversation = ownership.get_ai_conversation(db, user_id, conversation_id)
            if conversation is None:
                raise ConversationNotFoundError

        user_msg = AIMessage(
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content=cleaned_message,
        )
        assistant_msg = AIMessage(
            conversation_id=conversation.id,
            role=MessageRole.ASSISTANT,
            content=assistant_reply,
        )
        db.add_all([user_msg, assistant_msg])
        db.flush()

        response = AssistantChatResponse(
            conversation_id=conversation.id,
            title=conversation.title,
            user_message=AIMessageResponse.model_validate(user_msg),
            assistant_message=AIMessageResponse.model_validate(assistant_msg),
            model=gemini.model,
            is_simulated=grounded.is_simulated,
        )

    return response
