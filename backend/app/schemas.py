from typing import Annotated

from pydantic import BaseModel, Field, ConfigDict, StringConstraints

# One question: spaces trimmed from both ends, not empty, not absurdly long.
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Citation(BaseModel):
    """ The source of the information """
    document: str
    page: int | None = None
    row: int | None = None
    ref: int | None = None      # the [n] number used in the answer text
    text: str | None = None     # the passage itself, so the page can show it


class QuestionResult(BaseModel):
    """ The result, processed by Claude through API with custom conditions """
    question: str
    answer: str
    answerable: bool
    citations: list[Citation] = []
    error: str | None = None    # set only when this one question failed (the others still come back)


class AskRequest(BaseModel):
    """ The questions being sent """
    questions: list[Question] = Field(min_length=1, max_length=20)
    documents: list[str] | None = None   # search only these documents; None means all of them
    model_config = ConfigDict(extra="forbid")


class AskResponse(BaseModel):
    """ The list of results, which could contain multiple QuestionResults """
    results: list[QuestionResult]


class DocumentInfo(BaseModel):
    """ One document in the library """
    name: str
    kind: str                   # "pdf" or "csv"
    chunks: int
    pages: int | None = None    # PDF: pages that contain text
    rows: int | None = None     # CSV: data rows
    is_sample: bool = False


class DocumentList(BaseModel):
    documents: list[DocumentInfo]
