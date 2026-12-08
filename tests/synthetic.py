"""Constants describing the synthetic seed rows (see conftest.seeded)."""

SEED_NAMES = {"KEN": "Kenya", "TZA": "Tanzania", "UGA": "Uganda", "RWA": "Rwanda",
              "ETH": "Ethiopia", "GHA": "Ghana", "ZMB": "Zambia", "SEN": "Senegal"}
# 2019 excess_light for the six "good" countries
EXCESS_2019 = {"KEN": 10.0, "TZA": 100.0, "UGA": 1000.0, "RWA": 40.0, "ETH": 400.0, "GHA": 4000.0}
# growth factor excess_2019 / excess_2013 (all different so growth x has variance)
GROWTH = {"KEN": 1.1, "TZA": 1.3, "UGA": 1.2, "RWA": 2.0, "ETH": 1.5, "GHA": 1.05}
BBOX = [30.0, -5.0, 42.0, 5.0]
INDICATOR = "NY.GDP.MKTP.KD"
RETRIEVED = "2026-01-01T00:00:00Z"
