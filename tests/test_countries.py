"""HREA name -> ISO3 mapping."""
import re

import pytest

from backend import countries, hrea
from backend.countries import HREA_TO_ISO3, UnmappedCountryError, hrea_to_iso3

ISO3_RE = re.compile(r"^[A-Z]{3}$")


def test_every_hrea_name_maps_to_a_three_capital_letter_code():
    bad = {n: c for n, c in HREA_TO_ISO3.items() if not ISO3_RE.match(c)}
    assert bad == {}


def test_spec_says_89_countries_and_the_table_has_89():
    assert len(HREA_TO_ISO3) == 89


def test_no_two_hrea_names_share_an_iso3_code():
    codes = list(HREA_TO_ISO3.values())
    dupes = sorted({c for c in codes if codes.count(c) > 1})
    assert dupes == []


def test_names_use_underscore_form_like_hrea_item_ids():
    assert not [n for n in HREA_TO_ISO3 if " " in n]


# The names that do not match World Bank spelling are the risky ones; these ISO 3166-1
# alpha-3 codes are checked against the standard, not against the table itself.
@pytest.mark.parametrize("name,iso3", [
    ("Kenya", "KEN"), ("Burkina_Faso", "BFA"), ("DR_Congo", "COD"), ("Congo_Republic", "COG"),
    ("Ivory_Coast", "CIV"), ("Cape_Verde", "CPV"), ("Hong_Kong", "HKG"),
    ("South_Korea", "KOR"), ("Timor-Leste", "TLS"), ("Guinea-Bissau", "GNB"), ("Guinea", "GIN"),
    ("Eswatini", "SWZ"), ("Laos", "LAO"), ("Vietnam", "VNM"), ("Tanzania", "TZA"),
    ("Gambia", "GMB"), ("Sao_Tome_and_Principe", "STP"), ("Marshall_Islands", "MHL"),
    ("Papua_New_Guinea", "PNG"), ("Trinidad_and_Tobago", "TTO"), ("Bolivia", "BOL"),
    ("Puerto_Rico", "PRI"), ("Bangladesh", "BGD"), ("Nigeria", "NGA"), ("Niger", "NER"),
])
def test_known_tricky_names(name, iso3):
    assert hrea_to_iso3(name) == iso3


def test_unknown_name_raises_instead_of_guessing():
    with pytest.raises(UnmappedCountryError) as e:
        hrea_to_iso3("Atlantis")
    assert "Atlantis" in str(e.value)


@pytest.mark.parametrize("bad", ["", "kenya", "KENYA", "Burkina Faso", "Kenya ", None])
def test_lookup_is_exact_not_fuzzy(bad):
    with pytest.raises(UnmappedCountryError):
        hrea_to_iso3(bad)


def test_unmapped_error_is_a_keyerror_subclass():
    assert issubclass(UnmappedCountryError, KeyError)


def test_check_against_world_bank_passes_when_all_codes_present():
    countries.check_against_world_bank(set(HREA_TO_ISO3.values()) | {"USA"})


def test_check_against_world_bank_raises_naming_the_missing_code():
    wb = set(HREA_TO_ISO3.values()) - {"KEN"}
    with pytest.raises(UnmappedCountryError) as e:
        countries.check_against_world_bank(wb)
    assert "KEN" in str(e.value)


@pytest.mark.parametrize("item_id,name,year", [
    ("HREA_Kenya_2019_v1", "Kenya", 2019),
    ("HREA_Burkina_Faso_2012_v1", "Burkina_Faso", 2012),
    ("HREA_Timor-Leste_2015_v1", "Timor-Leste", 2015),
    ("HREA_DR_Congo_2018_v1", "DR_Congo", 2018),
])
def test_item_id_pattern_extracts_name_and_year_that_the_table_resolves(item_id, name, year):
    m = hrea._ITEM_RE.match(item_id)
    assert m and (m.group(1), int(m.group(2))) == (name, year)
    assert hrea_to_iso3(m.group(1))


@pytest.mark.network
def test_every_iso3_exists_in_the_live_world_bank_country_list():
    from backend import config
    from backend.http import client
    r = client().get(f"{config.WB_BASE}/country?format=json&per_page=400")
    r.raise_for_status()
    wb = {c["id"] for c in r.json()[1]}
    assert len(wb) > 200
    countries.check_against_world_bank(wb)


@pytest.mark.network
def test_every_name_in_the_live_hrea_catalog_is_mapped():
    items = hrea.list_items()   # raises UnmappedCountryError on any unmapped HREA name
    assert len(items) == 711    # SPEC: 711 items
    names = {i["hrea_name"] for i in items}
    assert len(names) == 89
    assert names == set(HREA_TO_ISO3)   # no mapped name unused, none missing
