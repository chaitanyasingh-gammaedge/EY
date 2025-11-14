from pathlib import Path
from typing import Set,Dict

class AppConfig:
    # File handling
    ALLOWED_EXTENSIONS: Set[str] = {'.pdf', '.docx', '.xlsx', '.txt', '.jpg', '.png', '.tiff', '.csv'}
    MAX_FILES: int = 5
    MAX_FILE_SIZE: int = 50 * 1024 * 1024  # 50MB
    
    # Directories
    TEMP_DIR: Path = Path("temp")
    
    # API settings
    API_TITLE: str = "Document Processing API"
    API_VERSION: str = "1.0.0"
    
    # Processing settings
    DEFAULT_USE_AZURE_REDACTION: bool = True
    REQUEST_TIMEOUT: int = 300  # 5 minutes
    
   