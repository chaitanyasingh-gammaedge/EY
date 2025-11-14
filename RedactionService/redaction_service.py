"""
Redaction Service - Centralized PII redaction and unredaction for document processing
Provides clean, team-friendly methods for integrating PII protection into any workflow.
"""

import json
import logging
from typing import Dict, List, Tuple, Optional, Any, Union
from utils.redaction import RAGCustomRedactor
from utils.util import get_ai_client



class DocumentRedactionService:
    """
    Centralized service for PII redaction and unredaction in document processing workflows.
    
    This service provides easy-to-use methods for your team to integrate PII protection
    without needing to understand the underlying redaction complexity.
    """
    
    def __init__(self, logger: Optional[logging.Logger] = None, 
                 mask_character: str = "X", 
                 confidence_threshold: float = 0.5):
        """
        Initialize the redaction service.
        
        Args:
            logger: Optional logger instance
            mask_character: Character used for masking (default: "X")
            confidence_threshold: Minimum confidence for PII detection (default: 0.5)
        """
        self.logger = logger or logging.getLogger(__name__)
        self.redaction_config = {
            "mask_character": mask_character,
            "confidence_threshold": confidence_threshold
        }
        self._redaction_engine = None
        self._redactor = None
        self._entity_map = {}
        
    def _initialize_redaction_components(self):
        """Initialize redaction engine and redactor if not already done."""
        if self._redaction_engine is None or self._redactor is None:
            try:
                self._redaction_engine, self._redactor = get_ai_client(self.logger)
                self._redactor.redaction_config = self.redaction_config
                self.logger.info("Redaction components initialized successfully")
            except Exception as e:
                self.logger.error(f"Failed to initialize redaction components: {str(e)}")
                raise
    
    def redact_text(self, text: str, language: str = "en") -> Tuple[str, Dict]:
        """
        Redact PII from a single text string.
        
        Args:
            text: Input text to redact
            language: Language code (default: "en")
            
        Returns:
            Tuple containing (redacted_text, entity_map)
            
        Example:
            >>> service = DocumentRedactionService()
            >>> redacted, entity_map = service.redact_text("Hi, I'm John Smith, email: john@company.com")
            >>> print(redacted)
            "Hi, I'm REDACTED_NAME_1a2b3, email: j***@c******.com"
        """
        self._initialize_redaction_components()
        
        try:
            self.logger.info(f"Starting redaction for text of length: {len(text)}")
            
            redacted_text, entity_map = self._redaction_engine.redact_text(
                text=text, 
                custom_redactor=self._redactor, 
                language=language
            )
            
            # Store entity map for later unredaction
            self._entity_map.update(entity_map)
            
            self.logger.info(f"Redaction completed. Found {len(entity_map)} PII entities")
            return redacted_text, entity_map
            
        except Exception as e:
            self.logger.error(f"Error during text redaction: {str(e)}")
            raise
    
    def redact_text_list(self, text_list: List[str], language: str = "en") -> Tuple[List[str], Dict]:
        """
        Redact PII from a list of text strings.
        
        Args:
            text_list: List of texts to redact
            language: Language code (default: "en")
            
        Returns:
            Tuple containing (list_of_redacted_texts, combined_entity_map)
            
        Example:
            >>> service = DocumentRedactionService()
            >>> texts = ["John Smith works here", "Contact: jane@email.com"]
            >>> redacted_list, entity_map = service.redact_text_list(texts)
        """
        self._initialize_redaction_components()
        
        redacted_texts = []
        combined_entity_map = {}
        
        try:
            for i, text in enumerate(text_list):
                self.logger.info(f"Redacting text {i+1}/{len(text_list)}")
                
                redacted_text, entity_map = self._redaction_engine.redact_text(
                    text=text,
                    custom_redactor=self._redactor,
                    language=language
                )
                
                redacted_texts.append(redacted_text)
                combined_entity_map.update(entity_map)
            
            # Store combined entity map
            self._entity_map.update(combined_entity_map)
            
            self.logger.info(f"Batch redaction completed for {len(text_list)} texts")
            return redacted_texts, combined_entity_map
            
        except Exception as e:
            self.logger.error(f"Error during batch redaction: {str(e)}")
            raise
    
    def unredact_text(self, redacted_text: str, entity_map: Optional[Dict] = None) -> str:
        """
        Restore original text from redacted text using entity mapping.
        
        Args:
            redacted_text: Text with PII redacted
            entity_map: Optional entity map (uses stored map if not provided)
            
        Returns:
            Original text with PII restored
            
        Example:
            >>> service = DocumentRedactionService()
            >>> original = service.unredact_text("Hi, I'm REDACTED_NAME_1a2b3")
            >>> print(original)
            "Hi, I'm John Smith"
        """
        try:
            # Use provided entity map or stored one
            map_to_use = entity_map or self._entity_map
            
            if not map_to_use:
                self.logger.warning("No entity map available for unredaction")
                return redacted_text
            
            # Create redactor with the entity map
            redactor = RAGCustomRedactor(
                redaction_config=self.redaction_config,
                entity_map=map_to_use
            )
            
            unredacted_text = redactor.unmask_pii(redacted_text)
            
            self.logger.info("Text unredaction completed successfully")
            return unredacted_text
            
        except Exception as e:
            self.logger.error(f"Error during text unredaction: {str(e)}")
            raise
    
    def unredact_json_output(self, json_data: Union[str, Dict, List], 
                           entity_map: Optional[Dict] = None) -> Union[Dict, List]:
        """
        Unredact PII in JSON output data.
        
        Args:
            json_data: JSON data (string, dict, or list) containing redacted PII
            entity_map: Optional entity map (uses stored map if not provided)
            
        Returns:
            JSON data with PII restored
            
        Example:
            >>> service = DocumentRedactionService()
            >>> data = {"name": "REDACTED_NAME_1a2b3", "email": "j***@c******.com"}
            >>> original = service.unredact_json_output(data)
            >>> print(original)
            {"name": "John Smith", "email": "john@company.com"}
        """
        try:
            # Convert to string if needed
            if isinstance(json_data, (dict, list)):
                json_string = json.dumps(json_data, ensure_ascii=False, indent=2)
            else:
                json_string = str(json_data)
            
            # Unredact the string
            unredacted_string = self.unredact_text(json_string, entity_map)
            
            # Clean up and parse back to JSON
            import re
            import ast
            
            # Remove markdown formatting if present
            cleaned = re.sub(r"```(json)?```$", "", unredacted_string, flags=re.IGNORECASE)
            cleaned = cleaned.replace("\n", "").replace("\t", "")
            
            # Parse back to JSON
            try:
                parsed_output = ast.literal_eval(cleaned)
                return json.loads(json.dumps(parsed_output, ensure_ascii=False))
            except:
                # Fallback to direct JSON parsing
                return json.loads(cleaned)
                
        except Exception as e:
            self.logger.error(f"Error during JSON unredaction: {str(e)}")
            raise
    
    def get_entity_map(self) -> Dict:
        """
        Get the current entity mapping for debugging or storage.
        
        Returns:
            Dictionary mapping original PII to redacted values
        """
        return self._entity_map.copy()
    
    def set_entity_map(self, entity_map: Dict):
        """
        Set entity mapping (useful when loading from storage).
        
        Args:
            entity_map: Dictionary mapping original PII to redacted values
        """
        self._entity_map = entity_map.copy()
        if self._redactor:
            self._redactor.entity_map = entity_map
    
    def clear_entity_map(self):
        """Clear the stored entity mapping."""
        self._entity_map = {}
        if self._redactor:
            self._redactor.entity_map = {}


# Convenience functions for quick integration
def redact_document_text(text_list: List[str], language: str = "en") -> Tuple[List[str], Dict]:
    """
    Quick function to redact a list of document texts.
    
    Args:
        text_list: List of extracted text from documents
        language: Language code
        
    Returns:
        Tuple of (redacted_texts, entity_map)
    """
    service = DocumentRedactionService()
    return service.redact_text_list(text_list, language)


def unredact_extraction_output(extracted_data: Union[str, Dict, List], 
                             entity_map: Dict) -> Union[Dict, List]:
    """
    Quick function to unredact final extraction output.
    
    Args:
        extracted_data: Final extracted data with redacted PII
        entity_map: Entity mapping from redaction phase
        
    Returns:
        Data with original PII restored
    """
    service = DocumentRedactionService()
    return service.unredact_json_output(extracted_data, entity_map)


# Example usage and testing
if __name__ == "__main__":
    # Example usage
    service = DocumentRedactionService()
    
    # Test single text redaction
    sample_text = "Hello, my name is John Smith. Email: john.smith@company.com, Phone: +1-555-123-4567"
    redacted, entity_map = service.redact_text(sample_text)
    print(f"Original: {sample_text}")
    print(f"Redacted: {redacted}")
    print(f"Entity Map: {entity_map}")
    
    # Test unredaction
    unredacted = service.unredact_text(redacted)
    print(f"Unredacted: {unredacted}")