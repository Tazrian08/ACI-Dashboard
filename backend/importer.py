from __future__ import annotations

import csv
import io
import re
from typing import Any

from openpyxl import load_workbook

from backend.db import write_db
from backend.timeutil import now_utc_iso

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "code": (
        "code",
        "product code",
        "item code",
        "sku",
        "model",
        "model code",
        "part code",
        "part no",
        "part number",
        "item no",
    ),
    "name": (
        "name",
        "product name",
        "item name",
        "product",
        "description",
        "item description",
        "title",
    ),
    "category": (
        "category",
        "product category",
        "group",
        "item group",
        "segment",
        "type",
        "sub category",
        "subcategory",
    ),
    "opening_stock": (
        "opening stock",
        "stock",
        "qty",
        "quantity",
        "opening qty",
        "closing stock",
        "on hand",
        "stock qty",
        "available stock",
        "units",
    ),
    "mrp": (
        "mrp",
        "price",
        "unit price",
        "retail price",
        "mrp bdt",
        "mrp (bdt)",
        "selling price",
        "dp",
    ),
}


def _normalise_header(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[_/\-]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _detect_columns(headers: list[str], overrides: dict[str, str] | None = None) -> dict[str, str | None]:
    norm_to_orig: dict[str, str] = {}
    for h in headers:
        norm = _normalise_header(h)
        if norm and norm not in norm_to_orig:
            norm_to_orig[norm] = h

    mapping: dict[str, str | None] = {k: None for k in HEADER_ALIASES}
    if overrides:
        for field, col in overrides.items():
            if field in mapping and col in headers:
                mapping[field] = col

    for field, aliases in HEADER_ALIASES.items():
        if mapping[field] is not None:
            continue
        for alias in aliases:
            if alias in norm_to_orig:
                mapping[field] = norm_to_orig[alias]
                break
        if mapping[field] is None:
            for norm, orig in norm_to_orig.items():
                if orig in mapping.values():
                    continue
                if any(alias in norm for alias in aliases if len(alias) >= 4):
                    mapping[field] = orig
                    break
    return mapping


def parse_tabular_bytes(filename: str, content: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    lower = (filename or "").lower()
    if lower.endswith(".csv"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
        reader = csv.DictReader(io.StringIO(text))
        headers = [str(h).strip() for h in (reader.fieldnames or []) if str(h or "").strip()]
        rows: list[dict[str, Any]] = []
        for raw_row in reader:
            cleaned = {str(k).strip(): v for k, v in raw_row.items() if k is not None and str(k).strip()}
            if any(str(v or "").strip() for v in cleaned.values()):
                rows.append(cleaned)
        return headers, rows

    if lower.endswith(".xlsx") or lower.endswith(".xlsm"):
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            ws = wb.active
            iterator = ws.iter_rows(values_only=True)
            header_row = None
            for candidate in iterator:
                if any(str(c or "").strip() for c in candidate):
                    header_row = candidate
                    break
            if not header_row:
                return [], []
            headers: list[str] = []
            seen: dict[str, int] = {}
            for idx, cell in enumerate(header_row):
                base = str(cell or "").strip() or f"Column {idx + 1}"
                count = seen.get(base, 0)
                seen[base] = count + 1
                headers.append(base if count == 0 else f"{base} ({count + 1})")
            rows = []
            for values in iterator:
                if not values or not any(str(v or "").strip() for v in values):
                    continue
                row_dict = {
                    headers[i]: values[i] if i < len(values) else None
                    for i in range(len(headers))
                }
                rows.append(row_dict)
            return headers, rows
        finally:
            wb.close()

    raise ValueError("Unsupported file format. Please upload a .xlsx or .csv file.")


def _parse_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        num = float(text)
    except ValueError:
        return None
    if not num.is_integer():
        return None
    return int(num)


def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    for token in ("bdt", "tk", "৳"):
        text = re.sub(rf"(?i){re.escape(token)}\.?", "", text).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _clean_code(value: Any) -> str:
    return str(value or "").strip().upper()


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def build_import_preview(
    *,
    stock_file: tuple[str, bytes] | None = None,
    product_file: tuple[str, bytes] | None = None,
    stock_mapping_override: dict[str, str] | None = None,
    product_mapping_override: dict[str, str] | None = None,
) -> dict[str, Any]:
    if stock_file is None and product_file is None:
        raise ValueError("Please upload at least one stock or product file (.xlsx or .csv).")

    stock_headers: list[str] = []
    stock_rows: list[dict[str, Any]] = []
    stock_map: dict[str, str | None] = {}
    if stock_file is not None:
        stock_headers, stock_rows = parse_tabular_bytes(stock_file[0], stock_file[1])
        stock_map = _detect_columns(stock_headers, stock_mapping_override)

    product_headers: list[str] = []
    product_rows: list[dict[str, Any]] = []
    product_map: dict[str, str | None] = {}
    if product_file is not None:
        product_headers, product_rows = parse_tabular_bytes(product_file[0], product_file[1])
        product_map = _detect_columns(product_headers, product_mapping_override)

    merged: dict[str, dict[str, Any]] = {}
    duplicate_codes: set[str] = set()
    invalid_rows: list[dict[str, Any]] = []

    def ensure_entry(code: str) -> dict[str, Any]:
        if code not in merged:
            merged[code] = {
                "code": code,
                "name": "",
                "category": "",
                "opening_stock": None,
                "mrp": None,
                "in_stock_file": False,
                "in_product_file": False,
                "issues": [],
            }
        return merged[code]

    # Process product list file first
    if product_file is not None:
        seen_in_product: set[str] = set()
        code_col = product_map.get("code")
        if not code_col:
            raise ValueError("Could not detect a product code column in the product list file.")
        for idx, row in enumerate(product_rows, start=2):
            code = _clean_code(row.get(code_col))
            if not code:
                invalid_rows.append({"source": "product_file", "row": idx, "reason": "Missing product code."})
                continue
            entry = ensure_entry(code)
            entry["in_product_file"] = True
            if code in seen_in_product:
                duplicate_codes.add(code)
                entry["issues"].append("Duplicate code in product file (latest row kept).")
            seen_in_product.add(code)

            if product_map.get("name"):
                name = _clean_text(row.get(product_map["name"]))
                if name:
                    entry["name"] = name
            if product_map.get("category"):
                cat = _clean_text(row.get(product_map["category"]))
                if cat:
                    entry["category"] = cat
            if product_map.get("mrp"):
                raw_mrp = row.get(product_map["mrp"])
                mrp = _parse_float(raw_mrp)
                if raw_mrp is not None and str(raw_mrp).strip() != "" and mrp is None:
                    entry["issues"].append(f"Invalid MRP value: {raw_mrp!r}.")
                elif mrp is not None:
                    entry["mrp"] = mrp
            if product_map.get("opening_stock"):
                raw_stock = row.get(product_map["opening_stock"])
                stock = _parse_int(raw_stock)
                if raw_stock is not None and str(raw_stock).strip() != "" and stock is None:
                    entry["issues"].append(f"Invalid stock value: {raw_stock!r}.")
                elif stock is not None and entry["opening_stock"] is None:
                    entry["opening_stock"] = stock

    # Process stock file
    if stock_file is not None:
        seen_in_stock: set[str] = set()
        code_col = stock_map.get("code")
        if not code_col:
            raise ValueError("Could not detect a product code column in the stock file.")
        for idx, row in enumerate(stock_rows, start=2):
            code = _clean_code(row.get(code_col))
            if not code:
                invalid_rows.append({"source": "stock_file", "row": idx, "reason": "Missing product code."})
                continue
            entry = ensure_entry(code)
            entry["in_stock_file"] = True
            if code in seen_in_stock:
                duplicate_codes.add(code)
                entry["issues"].append("Duplicate code in stock file (latest row kept).")
            seen_in_stock.add(code)

            if stock_map.get("name") and not entry["name"]:
                name = _clean_text(row.get(stock_map["name"]))
                if name:
                    entry["name"] = name
            if stock_map.get("category") and not entry["category"]:
                cat = _clean_text(row.get(stock_map["category"]))
                if cat:
                    entry["category"] = cat
            if stock_map.get("opening_stock"):
                raw_stock = row.get(stock_map["opening_stock"])
                stock = _parse_int(raw_stock)
                if raw_stock is not None and str(raw_stock).strip() != "" and stock is None:
                    entry["issues"].append(f"Invalid opening stock value: {raw_stock!r}.")
                elif stock is not None:
                    entry["opening_stock"] = stock
            if stock_map.get("mrp") and entry["mrp"] is None:
                raw_mrp = row.get(stock_map["mrp"])
                mrp = _parse_float(raw_mrp)
                if raw_mrp is not None and str(raw_mrp).strip() != "" and mrp is None:
                    entry["issues"].append(f"Invalid MRP value: {raw_mrp!r}.")
                elif mrp is not None:
                    entry["mrp"] = mrp

    both_files = stock_file is not None and product_file is not None
    preview_rows: list[dict[str, Any]] = []
    valid_count = 0
    error_count = 0
    warning_count = 0

    for code in sorted(merged.keys()):
        entry = merged[code]
        issues = list(entry["issues"])
        warnings: list[str] = []

        if both_files:
            if entry["in_stock_file"] and not entry["in_product_file"]:
                warnings.append("Present only in stock file (unmatched in product list).")
            elif entry["in_product_file"] and not entry["in_stock_file"]:
                warnings.append("Present only in product list (unmatched in stock file).")

        if not entry["name"]:
            issues.append("Missing product name.")
        if not entry["category"]:
            entry["category"] = "Uncategorised"
            warnings.append("Category missing; defaulted to 'Uncategorised'.")

        if entry["opening_stock"] is None:
            entry["opening_stock"] = 0
            warnings.append("Opening stock missing; defaulted to 0.")
        elif entry["opening_stock"] < 0:
            issues.append("Opening stock cannot be negative.")

        if entry["mrp"] is None:
            issues.append("Missing MRP.")
        elif entry["mrp"] < 0:
            issues.append("MRP cannot be negative.")

        blocking = [
            msg for msg in issues
            if "Duplicate code" not in msg
        ]
        # Treat duplicate notice as warning rather than blocker so managers can see & confirm
        dup_msgs = [msg for msg in issues if "Duplicate code" in msg]
        warnings.extend(dup_msgs)

        status = "error" if blocking else ("warning" if warnings else "valid")
        if status == "error":
            error_count += 1
        else:
            valid_count += 1
            if status == "warning":
                warning_count += 1

        preview_rows.append(
            {
                "code": entry["code"],
                "name": entry["name"],
                "category": entry["category"],
                "opening_stock": entry["opening_stock"],
                "mrp": round(entry["mrp"], 2) if entry["mrp"] is not None else None,
                "in_stock_file": entry["in_stock_file"],
                "in_product_file": entry["in_product_file"],
                "status": status,
                "errors": blocking,
                "warnings": warnings,
            }
        )

    return {
        "rows": preview_rows,
        "summary": {
            "total": len(preview_rows),
            "valid_for_import": valid_count,
            "warnings": warning_count,
            "errors": error_count,
            "invalid_source_rows": len(invalid_rows),
            "duplicate_codes": sorted(duplicate_codes),
        },
        "invalid_source_rows": invalid_rows,
        "stock_columns": {"headers": stock_headers, "detected": stock_map},
        "product_columns": {"headers": product_headers, "detected": product_map},
    }


def commit_import_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        raise ValueError("No rows provided to import.")

    normalised: list[tuple[str, str, str, int, float]] = []
    seen: set[str] = set()
    for idx, row in enumerate(rows, start=1):
        code = _clean_code(row.get("code"))
        name = _clean_text(row.get("name"))
        category = _clean_text(row.get("category")) or "Uncategorised"
        opening_stock = _parse_int(row.get("opening_stock"))
        mrp = _parse_float(row.get("mrp"))

        if not code:
            raise ValueError(f"Row {idx}: product code is required.")
        if code in seen:
            raise ValueError(f"Row {idx}: duplicate product code '{code}' in commit payload.")
        seen.add(code)
        if not name:
            raise ValueError(f"Row {idx} ({code}): product name is required.")
        if opening_stock is None or opening_stock < 0:
            raise ValueError(f"Row {idx} ({code}): opening stock must be a non-negative integer.")
        if mrp is None or mrp < 0:
            raise ValueError(f"Row {idx} ({code}): MRP must be a non-negative number.")
        normalised.append((code, name, category, opening_stock, round(mrp, 2)))

    now = now_utc_iso()
    created = 0
    updated = 0
    with write_db() as conn:
        for code, name, category, opening_stock, mrp in normalised:
            existing = conn.execute("SELECT code FROM products WHERE code = ?", (code,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO products (code, name, category, opening_stock, mrp, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (code, name, category, opening_stock, mrp, now, now),
                )
                created += 1
            else:
                stock_row = conn.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN type = 'purchase' THEN units ELSE 0 END), 0) AS purchased,
                        COALESCE(SUM(CASE WHEN type = 'sale' THEN units ELSE 0 END), 0) AS sold
                    FROM transactions
                    WHERE product_code = ?
                    """,
                    (code,),
                ).fetchone()
                projected = opening_stock + int(stock_row["purchased"]) - int(stock_row["sold"])
                if projected < 0:
                    raise ValueError(
                        f"Cannot set opening stock of {code} to {opening_stock}: existing transactions would result in negative stock ({projected})."
                    )
                conn.execute(
                    """
                    UPDATE products
                    SET name = ?, category = ?, opening_stock = ?, mrp = ?, updated_at = ?
                    WHERE code = ?
                    """,
                    (name, category, opening_stock, mrp, now, code),
                )
                updated += 1
    return {"imported": created + updated, "created": created, "updated": updated}
