from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class ChatRequest(BaseModel):

    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None

    message: str = Field(
        min_length=1,
        max_length=2000,
    )

    confirmation_id: UUID | None = None

    request_id: UUID = Field(
        default_factory=uuid4
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value):

        value = value.strip()

        if not value:
            raise ValueError(
                "Message cannot be empty"
            )

        return value