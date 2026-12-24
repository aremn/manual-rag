from pydantic import BaseModel, Field

NOT_FOUND = "Not found in the provided manuals."


class Citation(BaseModel):
    path: str = Field(description="Document path exactly as returned by search.")
    page: int = Field(ge=1, description="1-based page number that supports the answer.")
    quote: str = Field(description="Short supporting quote, copied from that page.")


class Answer(BaseModel):
    answer: str = Field(description=f"Answer based only on the documents, or exactly '{NOT_FOUND}'")
    citations: list[Citation] = Field(description="Empty only if the answer was not found.")
