"""
Table Transformer Parser
========================
Uses Microsoft's Table Transformer models to extract structured tables
from images with high accuracy.

Pipeline:
  Stage 1: Table Detection      (microsoft/table-transformer-detection)
  Stage 2: Structure Recognition (microsoft/table-transformer-structure-recognition)
  Stage 3: Cell OCR + Markdown  (pytesseract per-cell extraction)
"""

import logging
import os
import numpy as np
from typing import List, Optional, Tuple

import pytesseract
from PIL import Image

# Explicitly set Tesseract path for Windows environments
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

logger = logging.getLogger(__name__)

# ── Label mappings ────────────────────────────────────────────────────────────
DETECTION_LABELS = {
    0: "table",
    1: "table rotated",
}

STRUCTURE_LABELS = {
    0: "table",
    1: "table column",
    2: "table row",
    3: "table column header",
    4: "table projected row header",
    5: "table spanning cell",
    6: "no object",
}


def _load_models():
    """Lazy-load the two Table Transformer models (downloaded once, cached locally)."""
    from transformers import AutoImageProcessor, TableTransformerForObjectDetection
    import torch

    logger.info("Loading Table Transformer models from HuggingFace cache...")

    detection_processor = AutoImageProcessor.from_pretrained(
        "microsoft/table-transformer-detection"
    )
    detection_model = TableTransformerForObjectDetection.from_pretrained(
        "microsoft/table-transformer-detection"
    )
    detection_model.eval()

    structure_processor = AutoImageProcessor.from_pretrained(
        "microsoft/table-transformer-structure-recognition"
    )
    structure_model = TableTransformerForObjectDetection.from_pretrained(
        "microsoft/table-transformer-structure-recognition"
    )
    structure_model.eval()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    logger.info(f"Table Transformer using device: {device}")
    detection_model.to(device)
    structure_model.to(device)

    return (
        detection_processor, detection_model,
        structure_processor, structure_model,
        device,
    )


# Singleton model cache
_models = None


def _get_models():
    global _models
    if _models is None:
        _models = _load_models()
    return _models


# ── Core Extraction Functions ─────────────────────────────────────────────────

def _detect_tables(image: Image.Image, threshold: float = 0.7) -> List[List[int]]:
    """
    Stage 1: Use microsoft/table-transformer-detection to locate table bounding boxes.
    Returns a list of bounding boxes [x1, y1, x2, y2] in pixel coordinates.
    """
    import torch

    det_proc, det_model, _, _, device = _get_models()

    inputs = det_proc(images=image, return_tensors="pt").to(device)
    with torch.no_grad():
        outputs = det_model(**inputs)

    target_sizes = torch.tensor([image.size[::-1]])  # (height, width)
    results = det_proc.post_process_object_detection(
        outputs, threshold=threshold, target_sizes=target_sizes
    )[0]

    boxes = []
    for score, label, box in zip(results["scores"], results["labels"], results["boxes"]):
        label_name = DETECTION_LABELS.get(label.item(), "")
        if "table" in label_name:
            box = [int(v) for v in box.tolist()]
            boxes.append(box)
            logger.info(f"Table detected at {box} (confidence: {score:.2f})")

    return boxes


def _recognize_structure(table_image: Image.Image, threshold: float = 0.6) -> dict:
    """
    Stage 2: Use microsoft/table-transformer-structure-recognition to identify
    rows, columns, and cells inside a cropped table image.
    Returns dict with 'rows', 'columns', 'cells' as lists of bboxes.
    """
    import torch

    _, _, struct_proc, struct_model, device = _get_models()

    inputs = struct_proc(images=table_image, return_tensors="pt").to(device)
    with torch.no_grad():
        outputs = struct_model(**inputs)

    target_sizes = torch.tensor([table_image.size[::-1]])
    results = struct_proc.post_process_object_detection(
        outputs, threshold=threshold, target_sizes=target_sizes
    )[0]

    structure = {"rows": [], "columns": [], "spanning_cells": []}

    for score, label, box in zip(results["scores"], results["labels"], results["boxes"]):
        label_name = STRUCTURE_LABELS.get(label.item(), "no object")
        box = [int(v) for v in box.tolist()]

        if label_name == "table row":
            structure["rows"].append(box)
        elif label_name == "table column":
            structure["columns"].append(box)
        elif label_name == "table spanning cell":
            structure["spanning_cells"].append(box)

    # Sort rows top-to-bottom, columns left-to-right
    structure["rows"] = sorted(structure["rows"], key=lambda b: b[1])
    structure["columns"] = sorted(structure["columns"], key=lambda b: b[0])

    logger.info(
        f"Structure found: {len(structure['rows'])} rows, {len(structure['columns'])} cols"
    )
    return structure


def _ocr_cell(image: Image.Image, bbox: List[int], padding: int = 4) -> str:
    """OCR a single cell region from the table image."""
    x1, y1, x2, y2 = bbox
    x1 = max(0, x1 - padding)
    y1 = max(0, y1 - padding)
    x2 = min(image.width, x2 + padding)
    y2 = min(image.height, y2 + padding)

    cell_img = image.crop((x1, y1, x2, y2))
    text = pytesseract.image_to_string(cell_img, config="--psm 7").strip()
    return text.replace("\n", " ").strip()


def _build_markdown_table(table_image: Image.Image, structure: dict) -> str:
    """
    Stage 3: OCR each cell intersection (row bbox ∩ column bbox) and
    reconstruct a clean GitHub Flavored Markdown table.
    """
    rows = structure["rows"]
    cols = structure["columns"]

    if not rows or not cols:
        # Fallback: plain OCR of full table region
        return pytesseract.image_to_string(table_image).strip()

    grid: List[List[str]] = []
    for row_bbox in rows:
        row_data = []
        for col_bbox in cols:
            # Cell = intersection of row and column bounding boxes
            cell_bbox = [
                max(row_bbox[0], col_bbox[0]),
                max(row_bbox[1], col_bbox[1]),
                min(row_bbox[2], col_bbox[2]),
                min(row_bbox[3], col_bbox[3]),
            ]
            if cell_bbox[2] > cell_bbox[0] and cell_bbox[3] > cell_bbox[1]:
                cell_text = _ocr_cell(table_image, cell_bbox)
            else:
                cell_text = ""
            row_data.append(cell_text)
        grid.append(row_data)

    if not grid:
        return ""

    # Build GFM markdown
    num_cols = len(cols)
    header = "| " + " | ".join(grid[0]) + " |"
    separator = "| " + " | ".join(["---"] * num_cols) + " |"
    body_rows = [
        "| " + " | ".join(row) + " |"
        for row in grid[1:]
    ]

    return "\n".join([header, separator] + body_rows)


# ── Public API ────────────────────────────────────────────────────────────────

class TableTransformerParser:
    """
    High-accuracy table extractor using Microsoft Table Transformer.
    Detects tables in images, recognises their structure, OCRs each cell,
    and returns clean GFM markdown tables embedded in the full document text.
    """

    def __init__(self):
        logger.info("TableTransformerParser initialized (models load on first call).")

    def parse_image(self, file_path: str) -> str:
        """
        Main entry point. Returns full-text extraction from an image file,
        with any tables converted to GFM markdown tables.
        """
        logger.info(f"TableTransformerParser: processing {file_path}")

        image = Image.open(file_path).convert("RGB")

        # ── Stage 1: Detect tables ──────────────────────────────────────────
        table_boxes = _detect_tables(image)

        if not table_boxes:
            logger.info("No tables detected — falling back to plain OCR.")
            return pytesseract.image_to_string(image).strip()

        # ── Collect non-table regions for plain text OCR ────────────────────
        all_markdown_tables: List[str] = []

        for i, box in enumerate(table_boxes):
            x1, y1, x2, y2 = box
            table_crop = image.crop((x1, y1, x2, y2))

            # ── Stage 2: Recognise table structure ───────────────────────────
            structure = _recognize_structure(table_crop)

            # ── Stage 3: Build markdown table ────────────────────────────────
            md_table = _build_markdown_table(table_crop, structure)

            if md_table:
                logger.info(f"Table {i+1} extracted:\n{md_table[:200]}")
                all_markdown_tables.append(f"**Table {i + 1}:**\n\n{md_table}")

        # ── Get plain OCR text of the whole image ───────────────────────────
        plain_text = pytesseract.image_to_string(image).strip()

        # ── Combine plain text + tables ─────────────────────────────────────
        combined_parts = []
        if plain_text:
            combined_parts.append(plain_text)
        combined_parts.extend(all_markdown_tables)

        result = "\n\n---\n\n".join(combined_parts)
        logger.info(
            f"TableTransformerParser complete: {len(result)} chars, "
            f"{len(all_markdown_tables)} table(s) extracted as markdown."
        )
        return result
