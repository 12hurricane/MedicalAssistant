from pydantic import BaseModel, Field

# Chat messages are sent to an LLM provider; cap them to bound cost/abuse
# and to keep prompts reviewable. Longer clinical notes belong in the
# structured record, not a chat prompt.
MAX_CHAT_MESSAGE_CHARS = 4000


class AgentChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=MAX_CHAT_MESSAGE_CHARS,
        description="The patient's message to the AI agent.",
    )


class AgentChatResponse(BaseModel):
    response: str = Field(..., description="The AI agent's response text.")
