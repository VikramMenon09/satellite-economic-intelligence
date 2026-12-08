"""HREA country name -> ISO3 mapping.

HREA item ids use names like ``Burkina_Faso`` or ``DR_Congo`` that do not match
World Bank names, so every one of the 89 HREA names is mapped explicitly.
``check_against_world_bank`` verifies each ISO3 exists in the World Bank country
list, and ``hrea_to_iso3`` raises (never guesses) for a name that is not in the table.
"""
from __future__ import annotations

HREA_TO_ISO3: dict[str, str] = {
    "Algeria": "DZA", "Angola": "AGO", "Argentina": "ARG", "Bangladesh": "BGD",
    "Belize": "BLZ", "Benin": "BEN", "Bhutan": "BTN", "Bolivia": "BOL",
    "Botswana": "BWA", "Burkina_Faso": "BFA", "Burundi": "BDI", "Cambodia": "KHM",
    "Cameroon": "CMR", "Cape_Verde": "CPV", "Central_African_Republic": "CAF",
    "Chad": "TCD", "Colombia": "COL", "Comoros": "COM", "Congo_Republic": "COG",
    "DR_Congo": "COD", "Djibouti": "DJI", "Dominican_Republic": "DOM",
    "Ecuador": "ECU", "Egypt": "EGY", "El_Salvador": "SLV", "Eritrea": "ERI",
    "Eswatini": "SWZ", "Ethiopia": "ETH", "Gambia": "GMB", "Ghana": "GHA",
    "Grenada": "GRD", "Guatemala": "GTM", "Guinea": "GIN", "Guinea-Bissau": "GNB",
    "Guyana": "GUY", "Haiti": "HTI", "Honduras": "HND", "Hong_Kong": "HKG",
    "Indonesia": "IDN", "Iraq": "IRQ", "Ivory_Coast": "CIV", "Jamaica": "JAM",
    "Jordan": "JOR", "Kenya": "KEN", "Laos": "LAO", "Lesotho": "LSO",
    "Liberia": "LBR", "Libya": "LBY", "Madagascar": "MDG", "Malawi": "MWI",
    "Malaysia": "MYS", "Mali": "MLI", "Marshall_Islands": "MHL", "Mauritania": "MRT",
    "Mexico": "MEX", "Mozambique": "MOZ", "Namibia": "NAM", "Nepal": "NPL",
    "Nicaragua": "NIC", "Niger": "NER", "Nigeria": "NGA", "Pakistan": "PAK",
    "Panama": "PAN", "Papua_New_Guinea": "PNG", "Paraguay": "PRY", "Peru": "PER",
    "Puerto_Rico": "PRI", "Rwanda": "RWA", "Saint_Lucia": "LCA",
    "Sao_Tome_and_Principe": "STP", "Senegal": "SEN", "Sierra_Leone": "SLE",
    "Solomon_Islands": "SLB", "South_Africa": "ZAF", "South_Korea": "KOR",
    "Sri_Lanka": "LKA", "Suriname": "SUR", "Tanzania": "TZA", "Thailand": "THA",
    "Timor-Leste": "TLS", "Togo": "TGO", "Trinidad_and_Tobago": "TTO",
    "Tunisia": "TUN", "Uganda": "UGA", "Uruguay": "URY", "Vanuatu": "VUT",
    "Vietnam": "VNM", "Zambia": "ZMB", "Zimbabwe": "ZWE",
}


class UnmappedCountryError(KeyError):
    pass


def hrea_to_iso3(name: str) -> str:
    try:
        return HREA_TO_ISO3[name]
    except KeyError:
        raise UnmappedCountryError(
            f"HREA country name {name!r} has no ISO3 entry in backend/countries.py"
        ) from None


def check_against_world_bank(wb_iso3: set[str]) -> None:
    """Raise if any mapped ISO3 is absent from the World Bank country list."""
    missing = sorted((n, c) for n, c in HREA_TO_ISO3.items() if c not in wb_iso3)
    if missing:
        raise UnmappedCountryError(f"ISO3 codes not in the World Bank country list: {missing}")
    dupes = [c for c in set(HREA_TO_ISO3.values()) if list(HREA_TO_ISO3.values()).count(c) > 1]
    if dupes:
        raise UnmappedCountryError(f"duplicate ISO3 in mapping: {dupes}")
