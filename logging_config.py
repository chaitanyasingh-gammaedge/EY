import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path


def setup_logger(name:str=__name__,log_level:str='INFO'):
    # Create logs directory if it doesn't exist
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(exist_ok=True)
    
     # Create logger
    logger = logging.getLogger(name)
    
    # Configure the root logger
    # root_logger = logging.getLogger()
    # root_logger.setLevel(logging.INFO)
    
    # # Prevent duplicate handlers if logger already exists
    # if logger.handlers:
    #     return logger
    
    # Clear any existing handlers to avoid duplication

    if logger.handlers:
        logger.handlers.clear()
    
    
        
      # Set log level
    log_levels = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL
    }
    logger.setLevel(log_levels.get(log_level.upper(), logging.INFO))
    
    # Create formatter for detailed logs
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d -%(message)s', datefmt='%Y-%m-%d %H:%M:%S')
    
    # Add rotating file handler (10MB max size, keep 10 backup files)
    log_file = os.path.join(log_dir, "app.log")
    error_log_path = os.path.join(log_dir, 'error.log') 
    
    file_handler = RotatingFileHandler(
        log_file, 
        maxBytes=10*1024*1024,  # 10MB
        backupCount=10,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)
    
    # Error file handler (separate file for errors)
    error_handler = RotatingFileHandler(
        error_log_path,
        maxBytes=5*1024*1024,   # 5MB
        backupCount=3,
        encoding='utf-8'
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)

    
    # Optionally add console handler for development
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.WARNING)  # Only warnings and errors to console
    
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    logger.addHandler(error_handler)
    
     # Prevent propagation to root logger
    logger.propagate = False
    
    return logger

def get_logger(name:str=__name__):
    return setup_logger(name)
    # return logging.getLogger("redaction")

# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
# logger = logging.getLogger("payslip_redaction")
