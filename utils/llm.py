from pydantic import BaseModel, Field


class Usage(BaseModel):
    total_tokens: int = Field(description="Total token count consumed to create LLM response")
    input_tokens: int = Field(description="Input token count including prompt tokens count and query tokens count")
    completion_tokens: int = Field(description="Response completion token count")

class Content(BaseModel):
    content: str = Field(description="LLM response to the user content")
    issueSummary: str = Field(description="LLM response describing the issue with clear/concise way")
    keyActivitiesPerformed: str = Field(description="LLM response describing action taken on SR")
    openPointsandObstacles: str = Field(description="LLM response describing any open items in the SR")

class ClassificationContent(BaseModel):
    content: str = Field(description="LLM response to the user content")
    ticket_category: str = Field(description="LLM response classifying ticket category")
    ticket_subcategory: str = Field(description="LLM response classifying ticket subcategory")


class LLMResponse(BaseModel):
    content: Content
    usage: Usage

class ClassificationLLMResponse(BaseModel):
    content: ClassificationContent
    usage: Usage