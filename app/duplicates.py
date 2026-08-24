from datetime import datetime, timedelta, timezone

from .analyzer import similar_text_ratio
from .db import OPEN_STATUSES, query_all

WINDOW_DAYS = 45
GEO_TOLERANCE_DEG = 0.0005


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def find_similar_reports(
    description: str,
    latitude: float | None,
    longitude: float | None,
    address: str = "",
    exclude_id: int | None = None,
) -> list[dict]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).isoformat()
    placeholders = ",".join("?" for _ in OPEN_STATUSES)
    sql = (
        f"SELECT id, code, description, address, latitude, longitude, category, status, created_at "
        f"FROM reports WHERE status IN ({placeholders}) AND created_at >= ?"
    )
    params: list = [*OPEN_STATUSES, cutoff]
    if exclude_id is not None:
        sql += " AND id != ?"
        params.append(exclude_id)
    candidates = query_all(sql, tuple(params))

    results = []
    norm_address = address.strip().lower()
    for row in candidates:
        ratio = similar_text_ratio(description, row["description"])
        geo_close = False
        if latitude is not None and longitude is not None and row["latitude"] is not None:
            geo_close = (
                abs(latitude - row["latitude"]) <= GEO_TOLERANCE_DEG
                and abs(longitude - row["longitude"]) <= GEO_TOLERANCE_DEG
            )
        addr_overlap = bool(
            norm_address and row["address"] and norm_address in row["address"].lower()
        ) or bool(norm_address and row["address"] and row["address"].strip().lower() in norm_address)

        if geo_close or addr_overlap:
            location_factor = 1.0 if geo_close else 0.8
            score = ratio * 0.6 + location_factor * 0.4
            if score >= 0.35:
                results.append((row, round(score, 2)))
        elif ratio >= 0.65:
            results.append((row, round(ratio * 0.7, 2)))

    results.sort(key=lambda pair: pair[1], reverse=True)
    output = []
    for row, score in results[:3]:
        snippet = row["description"]
        if len(snippet) > 120:
            snippet = snippet[:117].rstrip() + "..."
        output.append({
            "id": row["id"],
            "code": row["code"],
            "score": score,
            "status": row["status"],
            "category": row["category"],
            "address": row["address"],
            "created_at": row["created_at"],
            "snippet": snippet,
        })
    return output
