import time

from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.database import SessionLocal

from app.models.entities import (
    Conversation,
    Message,
)

from app.schemas.chat import ChatRequest


TURN_LEASE_SECONDS = 240

HISTORY_LIMIT = 20


def begin_turn(
    user_id: UUID,
    payload: ChatRequest,
):

    turn_id = uuid4()

    with SessionLocal.begin() as db:

        if payload.conversation_id is None:

            if payload.confirmation_id is not None:
                raise HTTPException(
                    status_code=400,
                    detail="Conversation is required",
                )

            conversation = Conversation(
                user_id=user_id,
                title=payload.message[:80],
                context={},
            )

            db.add(conversation)
            db.flush()

        else:

            conversation = db.scalar(
                select(Conversation)
                .where(
                    Conversation.id
                    == payload.conversation_id,

                    Conversation.user_id
                    == user_id,
                )
                .with_for_update()
            )

            if conversation is None:
                raise HTTPException(
                    status_code=404,
                    detail="Conversation not found",
                )

        context = dict(
            conversation.context or {}
        )

        active = context.get("active_turn")

        if active and active.get(
            "expires_at", 0
        ) > time.time():

            raise HTTPException(
                status_code=409,
                detail=(
                    "Another message is already "
                    "being processed"
                ),
            )

        # Do not reuse pending checkout state
        # after an interrupted or expired turn.
        if active:
            conversation.pending_confirmation_id = None

        if context.get(
            "last_request_id"
        ) == str(payload.request_id):

            raise HTTPException(
                status_code=409,
                detail="Duplicate chat request",
            )

        pending_id = (
            conversation.pending_confirmation_id
        )

        if payload.confirmation_id is not None:

            if payload.confirmation_id != pending_id:

                raise HTTPException(
                    status_code=409,
                    detail="Order preview is stale",
                )

        previous_messages = db.scalars(
            select(Message)
            .where(
                Message.conversation_id
                == conversation.id
            )
            .order_by(
                Message.created_at.desc(),
                Message.id.desc(),
            )
            .limit(HISTORY_LIMIT)
        ).all()

        history = [
            {
                "role": message.role,
                "content": message.content,
            }
            for message in reversed(previous_messages)
        ]

        context["active_turn"] = {
            "id": str(turn_id),
            "expires_at": (
                time.time() + TURN_LEASE_SECONDS
            ),
        }

        context["last_request_id"] = str(
            payload.request_id
        )

        conversation.context = context

        # Claim the pending confirmation exactly once
        # for this conversation turn.
        conversation.pending_confirmation_id = None

        db.add(
            Message(
                conversation_id=conversation.id,
                role="user",
                content=payload.message,
                details={
                    "request_id": str(
                        payload.request_id
                    ),
                },
            )
        )

        return {
            "conversation_id": str(conversation.id),
            "turn_id": str(turn_id),
            "pending_confirmation_id": (
                str(pending_id)
                if pending_id
                else None
            ),
            "history": history,
        }


def finish_turn(
    user_id,
    turn,
    answer,
    pending_confirmation_id,
    details,
):

    with SessionLocal.begin() as db:

        conversation = db.scalar(
            select(Conversation)
            .where(
                Conversation.id
                == UUID(turn["conversation_id"]),

                Conversation.user_id
                == user_id,
            )
            .with_for_update()
        )

        if conversation is None:

            return False

        context = dict(
            conversation.context or {}
        )

        active = context.get(
            "active_turn", {}
        )

        if active.get("id") != turn["turn_id"]:

            return False

        context.pop(
            "active_turn",
            None,
        )

        conversation.context = context

        conversation.pending_confirmation_id = (
            UUID(pending_confirmation_id)
            if pending_confirmation_id
            else None
        )

        db.add(
            Message(
                conversation_id=conversation.id,
                role="assistant",
                content=answer or (
                    "Request interrupted. "
                    "Check your cart before retrying."
                ),
                details=details,
            )
        )

        return True


def list_conversations(user_id):

    with SessionLocal() as db:

        rows = db.scalars(
            select(Conversation)
            .where(
                Conversation.user_id == user_id
            )
            .order_by(
                Conversation.created_at.desc()
            )
            .limit(50)
        ).all()

        return {
            "conversations": [
                {
                    "id": str(row.id),
                    "title": row.title,
                    "created_at": (
                        row.created_at.isoformat()
                    ),
                }
                for row in rows
            ]
        }


def get_conversation(user_id, conversation_id):

    with SessionLocal() as db:

        conversation = db.scalar(
            select(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )

        if conversation is None:

            raise HTTPException(
                status_code=404,
                detail="Conversation not found",
            )

        messages = db.scalars(
            select(Message)
            .where(
                Message.conversation_id
                == conversation.id
            )
            .order_by(
                Message.created_at,
                Message.id,
            )
        ).all()

        return {
            "id": str(conversation.id),
            "title": conversation.title,
            "pending_confirmation_id": (
                str(
                    conversation.pending_confirmation_id
                )
                if conversation.pending_confirmation_id
                else None
            ),
            "messages": [
                {
                    "id": str(message.id),
                    "role": message.role,
                    "content": message.content,
                    "details": message.details or {},
                    "created_at": (
                        message.created_at.isoformat()
                    ),
                }
                for message in messages
            ],
        }