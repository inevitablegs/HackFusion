"""Approximate taluka-headquarters positions in Nanded district, for the hotspot map.

Taluka level only: the map never shows a village, locality or complainant. Positions are rounded
public-map coordinates of each taluka town (about ±5 km), enough for a schematic, not for navigation.
"""

TALUKA_POSITIONS: dict[str, tuple[float, float]] = {  # (lat, lon)
    "Nanded": (19.15, 77.31),
    "Ardhapur": (19.28, 77.38),
    "Mudkhed": (19.15, 77.50),
    "Bhokar": (19.21, 77.67),
    "Umri": (19.03, 77.64),
    "Dharmabad": (18.90, 77.85),
    "Biloli": (18.77, 77.72),
    "Naigaon": (18.95, 77.48),
    "Degloor": (18.55, 77.58),
    "Mukhed": (18.70, 77.37),
    "Kandhar": (18.88, 77.20),
    "Loha": (18.97, 77.12),
    "Hadgaon": (19.50, 77.65),
    "Himayatnagar": (19.43, 77.87),
    "Kinwat": (19.62, 78.20),
    "Mahur": (19.83, 77.92),
}
