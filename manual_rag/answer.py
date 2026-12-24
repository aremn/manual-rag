from pydantic import BaseModel, Field

NOT_FOUND = "Not found in the provided manuals."


class Citation(BaseModel):
    path: str = Field(description="Document path exactly as returned by search.")
    page: int = Field(ge=1, description="1-based page number that supports the answer.")
    quote: str = Field(description="Short supporting quote, copied from that page.")


class Answer(BaseModel):
    answer: str = Field(description="Answer based only on the documents, or a plain 'not found'.")
    citations: list[Citation]
