from pydantic import BaseModel,field_validator,Field
from typing import List, Optional, Dict

class AssociatedAttribute(BaseModel):
    key: str
    value: str
    
class Document(BaseModel):
    documentId: str
    documentURL: str
    associatedAttributesList: List[AssociatedAttribute]
    
class FieldContext(BaseModel):
    order:str
    context:str

class Field(BaseModel):
    fieldKey:str
    fieldName:str
    fieldType:str
    fieldHelpText:str
    additionalPrompt:Optional[str]=""
    additionalContext:Optional[str]=""
    fieldContextList:Optional[List[FieldContext]]=[]

class GridField(BaseModel):
    fieldKey:str
    fieldName:str
    fieldType:str
    fieldHelpText:str
    additionalPrompt:Optional[str]=""
    additionalContext:Optional[str]=""
    
class GridContext(BaseModel):
    order:str
    contextKey:str
    contextName:str
    
class Grid(BaseModel):
    gridKey:str
    gridName:str
    fieldList:List[GridField]  # Uses GridField instead of Field
    gridContextList:Optional[List[GridContext]]=[]
    
class ProcessingRequest(BaseModel):
    messageTypeVersion: str
    languageCode: str
    documentsList: List[Document]=[]
    fieldList: List[Field]=[]
    gridList: List[Grid]=[]
    
    @field_validator('documentsList')
    @classmethod
    def validate_documents_count(cls, v: List[Document]) -> List[Document]:
        if len(v) > 5:
            raise ValueError(f'Maximum 5 documents allowed, got {len(v)}')
        return v
    
    
# Responce models
class FieldValue(BaseModel):
    documentId: str
    retrievedValue: str
    confidenceScore: str
    pageNumber: str
    sectionName: str = ""

class FieldValuesList(BaseModel):
    fieldKey: str
    fieldValues: List[FieldValue]

class GridFieldValuesList(BaseModel):
    fieldKey: str
    fieldValues: List[FieldValue]

class GridRow(BaseModel):
    order: str
    documentId: str
    pageNumber: str
    sectionName: str = ""
    confidenceScore: str
    fieldValuesList: List[GridFieldValuesList]

class GridValuesList(BaseModel):
    gridKey: str
    documentId: str
    pageNumber: str
    sectionName: str = ""
    confidenceScore: str
    rowList: List[GridRow]

class ProcessingResponse(BaseModel):
    messageTypeVersion: str = ""
    requestIdentifier: str = ""
    status: str = "success"
    fieldValuesList: List['FieldValuesList'] = []
    gridValuesList: List['GridValuesList'] = []