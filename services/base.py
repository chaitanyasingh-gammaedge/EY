from typing import Optional
from functools import wraps

# from ..utils.logger import Logger # used for other envs

def log_operation(func):
    "Decorator for logging service operations"
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        self.logger.debug(f"Entering {func.__name__}", extra={
            "parameters": {
                "args": args,
                "kwargs": kwargs
            }
        })
        try:
            result = func(self, *args, **kwargs)
            self.logger.debug(f"Exiting {func.__name__}", extra={
                "result": result
            })
            return result
        except Exception as e:
            self.logger.exception(f"Error in {func.__name__}")
            raise
    return wrapper

class BaseService:
    """Base class implements logging"""
    def __init__(self, logger):
        self.logger = logger # or Logger.get_logger(self.__class__.__name__) # for other types of env