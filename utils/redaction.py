import re
import shortuuid
from collections import Counter
from typing import Dict, Optional

def unmasked_formatter(unmasked_text: str, entity_type: str) -> str:
    """
    Format PII text for better PII entity lookup
    """
    if entity_type=="NAME":
        return unmasked_text.title()
    elif entity_type in ['EMAIL', 'URL']:
        return unmasked_text.lower()
    elif entity_type in ["BANK_ACCOUNT_NUMBER", "PASSPORT_NUMBER", "DRIVER_ID", "LICENSE_PLATE"]:
        return unmasked_text.upper()
    else:
        return unmasked_text 
    
class RAGCustomRedactor:
    """Handle the logic of redacting discovered pii entities from given documents."""

    def __init__(self, redaction_config: dict, entity_map: Optional[Dict] = None):
        self.redaction_config = redaction_config
        if not entity_map:
            self.entity_map = {}
        else:
            self.entity_map = entity_map
        self.entities = []
        self.counter_entities = Counter()

    def _masker(self, unmasked_text: str, entity_type: str) -> str:
        """
        Custom maskers for each PII Entity Type
        """
        if entity_type == "EMAIL":
            return re.sub(
                r"(?=[^@]*@[^.]+\.)[^@](?<=.)",
                self.redaction_config["mask_character"],
                unmasked_text)
        elif entity_type == "BANK_ACCOUNT_NUMBER":
            return (len(unmasked_text[:-4]) * self.redaction_config["mask_character"] + unmasked_text[-4:])
        elif entity_type in [
            "IP_ADDRESS",
            "PASSPORT_NUMBER",
            "DRIVER_ID",
            "LICENSE_PLATE",
            "NAME",
            "URL",
            ]:
            self.counter_entities[entity_type] += 1 
            
            return (
                "REDACTED_"
                + entity_type
                + "_"
                + str(self.counter_entities[entity_type])
                + shortuuid.ShortUUID().random(length=4)
                )
        elif entity_type in ["CREDIT_DEBIT_NUMBER", "PHONE"]:
            return (len(unmasked_text) - 4) * self.redaction_config["mask_character"] + unmasked_text[-4:]
        elif entity_type=='SSN':
            return (
                3 * self.redaction_config["mask_character"]
                + "-"
                + 2 * self.redaction_config["mask_character"]
                + "-"
                + unmasked_text[-4:]             
                )
        else:
            return (
                "REDACTED_"
                + entity_type
                + "_"
                + shortuuid.ShortUUID().random(length=4)
                ) 

    def _get_masked_text(self, unmasked: str, entity_type: str) -> str:
        """
        Get masked text, perform entity lookup or log one for lookup
        Returns: masked_text
        """
        formatted_unmasked = unmasked_formatter(unmasked_text=unmasked, entity_type=entity_type) 
        masked_text = ''
        if formatted_unmasked in self.entity_map and formatted_unmasked != unmasked:
            masked_text = self.entity_map[formatted_unmasked]
            # doc_parts_list.append(masked_text)
        elif formatted_unmasked in self.entity_map and formatted_unmasked == unmasked:
            masked_text = self.entity_map[unmasked]
            # doc_parts_list.append(masked_text)
        else:
            masked_text = self._masker(unmasked_text=unmasked, entity_type=entity_type)
            self.entity_map[formatted_unmasked] = masked_text
            self.entities.append(unmasked)
            # doc_parts_list.append(masked_text)
        return masked_text
    
    def uni_redact(self, input_text, entities_list, ignore_entities=[]):
        """Redact the pii entities from given text."""
        #   print(f"entity map {entity_map}")
        doc_parts_list = []
        prev_entity = None
        entities = []

        for entity in entities_list:
            if entity["Score"] < self.redaction_config["confidence_threshold"]:
                continue
            entity_type = entity["Type"]
            if entity_type in ignore_entities:
                continue
            begin_offset = entity["BeginOffset"]
            end_offset = entity["EndOffset"]
            if prev_entity is None:
                doc_parts_list.append(input_text[:begin_offset])
            else:
                doc_parts_list.append(
                    input_text[prev_entity["EndOffset"] : begin_offset]
                )

            # Handling edge case where `now` is cosidered as DATE_TIME entity type in Azure Language Service
            if entity_type == "DATE_TIME" and input_text[begin_offset:end_offset].lower()=='now':
                doc_parts_list.append(input_text[begin_offset:end_offset]) 
            else:
                unmasked = input_text[begin_offset:end_offset]
                masked_text = self._get_masked_text(unmasked=unmasked, entity_type=entity_type)
                doc_parts_list.append(masked_text)

            prev_entity = entity
        if prev_entity is not None:
            doc_parts_list.append(input_text[prev_entity["EndOffset"] :])
        else:
            doc_parts_list.append(input_text)

        return "".join([doc_part for doc_part in doc_parts_list])

    def unmask_pii(self, redacted_text: str):
        """
        Unmask redacted words.
        """
        # Return original text, if nothing configured to filter
        if not self.entity_map:
            return redacted_text

        # start_time = datetime.datetime.now()
        target_text = redacted_text
        # count_occurrences = 0

        for real_word, redacted_word in self.entity_map.items():
            # replace is not a good solution, as it strips out all occurrences, even part of words.
            # instead, let's use regex to identify boundaries. This is still not perfect if a word is part of email separated by dots.
            # SUse below commented logic for AWS Comprehend to mitigate the edge case.

            # pattern = re.compile(rf"(?<=\b){redacted_word}(?=\b)", re.I)
            # count_occurrences += len(pattern.findall(target_text))
            # if count_occurrences>0:
            # pattern = "\b"+redacted_word+"\b"
            # target_text = re.sub(rf"{pattern}", entity_map[redacted_word], target_text)
            print("original: ", real_word)
            print("masked: ", redacted_text)
            # target_text = target_text.replace(redacted_word, real_word)

            if isinstance(redacted_word, list):
                for rw in redacted_word:
                    target_text = target_text.replace(rw, real_word)
            else:
                target_text = target_text.replace(redacted_word, real_word)

        return target_text


    

