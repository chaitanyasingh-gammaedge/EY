# Olympus Document Processing API

## Overview

The Olympus Document Processing API is a FastAPI-based service for extracting and processing structured data from documents (PDF, DOCX, etc.) using advanced NLP, redaction, and AI models (Azure OpenAI). It supports asynchronous, concurrent processing of multiple documents, redacts sensitive information, and returns structured field values.

---

## Features

- **Asynchronous, concurrent document processing**
- **Sensitive data redaction** (Azure or custom)
- **Field extraction using Azure OpenAI**
- **Structured JSON responses**
- **Robust error handling and logging**
- **API authentication middleware**
- **Health check and documentation endpoints**

---

## Architecture

```plaintext
           +-------------------+
           |   Client (UI/CLI) |
           +--------+----------+
                    |
                    v
           +--------+----------+
           |    FastAPI App    |
           +--------+----------+
                    |
    +---------------+-------------------+
    |                                   |
    v                                   v
+-----------+                  +------------------+
| FileManager|                 | ProcessingService|
+-----+-----+                  +--------+---------+
      |                                 |
      v                                 v
+-----+-------------------+   +---------+-------------------+
| Temp File Validation    |   | Async Document Processing   |
+------------------------+   +-----------------------------+
      |                                 |
      v                                 v
+-------------------+         +-----------------------------+
| Document Pipeline |<------->| LangGraph Workflow           |
| (extract, redact, |         | (extract, redact, AI, format)|
|  openai, format)  |         +-----------------------------+
+-------------------+                   |
                                        v
                              +----------------------+
                              | Azure/OpenAI Clients |
                              +----------------------+
```

---

## Main Components

- **app.py**: FastAPI application, API endpoints, middleware, and error handling.
- **main.py**: Core document processing pipeline using LangGraph (extract, redact, AI, format).
- **processing_service.py**: Orchestrates document processing, calls pipeline for each file.
- **file_manager.py**: Handles file validation, saving, and cleanup.
- **models.py**: Pydantic models for request/response and internal state.
- **logging_config.py**: Centralized logging setup.
- **authentication.py**: API authentication middleware.
- **config.py**: Application configuration and environment variables.

---

## API Endpoints

- `POST /process_documents`  
  Upload files and a JSON request to extract fields from documents.

- `GET /health`  
  Health check endpoint.

- `GET /`  
  API information and documentation link.

---

## How It Works

1. **Client uploads documents** and a JSON request specifying fields to extract.
2. **FileManager** validates and saves files to a temp directory.
3. **ProcessingService** runs the processing pipeline for each document asynchronously.
4. **LangGraph workflow** (in `main.py`) processes each document:
    - Extracts text
    - Redacts sensitive data
    - Sends redacted text to Azure OpenAI for field extraction
    - Unredacts the AI response
    - Formats the final result
5. **Results are aggregated** and returned as a structured JSON response.
6. **Temporary files are cleaned up** after processing.

---

## Example Request

```bash
curl -X POST "http://localhost:8000/process_documents" \
  -F "files=@/path/to/document1.pdf" \
  -F "files=@/path/to/document2.pdf" \
  -F "request_data={\"messageTypeVersion\": \"1.0\", \"documentsList\": [...], \"fieldList\": [...] }"
```

---

## Running the Application

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Set environment variables** (see `config.py` for details).

3. **Start the API:**
   ```bash
   uvicorn app:app --reload
   ```


## Error Handling & Logging

- All errors are logged with context.
- API returns clear error messages and HTTP status codes.
- Temporary files are always cleaned up, even on failure.

---

## Security

- API authentication middleware is included (`authentication.py`).
- CORS is enabled for all origins (can be restricted in production).

---

## Extending the Application

- Add new document types or field extraction logic in `main.py`.
- Integrate additional AI models or redaction services.
- Customize request/response models in `models.py`.

---

## License

MIT License

---

