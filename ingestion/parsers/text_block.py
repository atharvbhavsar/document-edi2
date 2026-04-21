from dataclasses import dataclass
from typing import List

@dataclass
class TextBlock:
    text: str
    bbox: List[int]  # [x1, y1, x2, y2]
    confidence: float
    page_number: int

@dataclass
class StructuredBlock:
    type: str  # heading, paragraph, table, list, etc.
    text: str
    page: int
    bbox: List[int]
    confidence: float
