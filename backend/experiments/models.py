from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
Identifiers = Annotated[list[Identifier], Field(max_length=100)]
QueryText = Annotated[str, Field(min_length=1, max_length=4000)]


class LabInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChunkRecipe(LabInput):
    version_ids: Annotated[list[Identifier], Field(min_length=1, max_length=100)]
    strategy: Literal["sentence", "markdown_then_sentence"] = "markdown_then_sentence"
    chunk_size: Literal[128, 256, 512, 1024] = 256
    chunk_overlap: Literal[0, 32, 64] = 0
    embedding_model: str | None = None
    sparse_model: str | None = None


class SearchSettings(LabInput):
    index_config_id: Identifier | None = None
    mode: Literal["semantic", "keyword", "hybrid"] | None = None
    top_k: Annotated[int, Field(strict=True, ge=1)] | None = None
    product_ids: Identifiers | None = None
    document_ids: Identifiers | None = None
    version_ids: Identifiers | None = None
    score_threshold: FiniteFloat | None = None


class SearchTest(SearchSettings):
    query: QueryText
    index_config_id: Identifier


class Notes(LabInput):
    notes: Annotated[str, Field(max_length=4000)] = ""


class Trial(SearchSettings, Notes):
    run_mode: Literal["retrieval_only", "direct_llm", "fixed_rag", "agentic_rag"]
    llm_model: Annotated[str, Field(max_length=200)] | None = None
    prompt: Annotated[str, Field(max_length=4000)] = ""

    @model_validator(mode="after")
    def require_index(self):
        if self.run_mode == "direct_llm" and self.index_config_id is not None:
            raise ValueError("Direct LLM runs require an empty index selection.")
        if self.run_mode != "direct_llm" and self.index_config_id is None:
            raise ValueError("This comparison mode requires an index.")
        return self


class Comparison(LabInput):
    query: QueryText
    trials: Annotated[list[Trial], Field(min_length=2, max_length=3)]

    @field_validator("query")
    @classmethod
    def nonempty_query(cls, value):
        if not value.strip():
            raise ValueError("Enter a query.")
        return value


class Confirmation(LabInput):
    confirmed: bool
