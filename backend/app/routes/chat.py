from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Request,
    HTTPException,
)

from fastapi.responses import StreamingResponse

from starlette.concurrency import run_in_threadpool

from app.models.entities import User

from app.utils.dependencies import get_current_user

from app.schemas.chat import ChatRequest

from app.services.chat_service import (
    begin_turn,
    get_conversation,
    list_conversations,
)

from app.agent.engine import stream_agent


router = APIRouter(
    prefix="/api/chat",
    tags=["Genie AI Agent"],
)


@router.post("/stream")
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
):

    authorization = request.headers.get(
        "Authorization",
        "",
    )

    scheme, _, token = authorization.partition(
        " "
    )

    if scheme.lower() != "bearer" or not token:

        raise HTTPException(
            status_code=401,
            detail="Bearer token required",
        )

    user_id = current_user.id

    turn = await run_in_threadpool(
        begin_turn,
        user_id,
        payload,
    )

    return StreamingResponse(
        stream_agent(
            user_id,
            token,
            payload,
            turn,
        ),

        media_type="text/event-stream",

        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations")
def conversation_list(
    current_user: User = Depends(get_current_user),
):

    return list_conversations(
        current_user.id
    )


@router.get("/conversations/{conversation_id}")
def conversation_detail(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
):

    return get_conversation(
        current_user.id,
        conversation_id,
    )