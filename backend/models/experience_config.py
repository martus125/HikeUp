"""
Mapowanie poziomów doświadczenia na limity tras.
Każdy poziom ma inne ograniczenia dotyczące stromości, trudności i przewyższenia.

Współczynniki kar są bezwymiarowe i skalują koszt bazowy krawędzi. Ich relacje
opisują konserwatywność profili (beginner > intermediate > advanced), a nie
wynik eksperymentu. Wartości są celowo zebrane tutaj, aby późniejszy benchmark
mógł je jawnie kalibrować bez zmiany implementacji algorytmu.
"""

CUSTOM_LIMIT_RANGES = {
    "max_elevation_gain_m": (1, 10000),
    "absolute_max_slope_percent": (5, 100),
    "max_difficulty": (1, 6),
    "max_distance_km": (0, 1000),
    "max_time_min": (0, 14400),
    "max_elevation_loss_m": (0, 10000),
}


def validate_custom_limits(limits):
    if not isinstance(limits, dict) or limits.keys() - CUSTOM_LIMIT_RANGES.keys():
        raise ValueError("Nieprawidłowe pola własnych limitów.")
    for key, value in limits.items():
        minimum, maximum = CUSTOM_LIMIT_RANGES[key]
        decimal = key == "max_distance_km"
        valid_types = (int, float) if decimal else (int,)
        if type(value) not in valid_types or not minimum <= value <= maximum:
            number = "liczbę" if decimal else "liczbę całkowitą"
            raise ValueError(f"{key}: podaj {number} od {minimum} do {maximum}.")


PROFILE_MATCH_WEIGHTS = {
    "slope": 30.0,
    "difficulty": 25.0,
    "elevation": 25.0,
    "detour": 10.0,
    "shelters": 10.0,
}

SHELTER_PREFERENCE_BONUS_FACTOR = 0.95
SHELTER_PREFERENCE_RADIUS_M = 1000.0
EXPERIENCE_LIMITS = {
    "beginner": {
        "name": "Podstawowy",
        "max_slope_percent": 15,           # Preferowany maksymalny % nachylenia
        "absolute_max_slope_percent": 45,  # Twarda granica rekomendacji
        "max_difficulty": 2,                # Skala SAC 1-6
        "max_elevation_gain_m": 300,        # Max przewyższenie w górę na trasę
        "max_consecutive_steep": 500,       # Max długość stromego fragmentu (m)
        "preferred_elevation_per_hour": 150, # Idealne tempo (m/h)
        "max_detour_ratio": 1.30,
        "max_acceptable_detour_ratio": 1.50,
        "max_reasonable_slope_percent": 100,
        "slope_penalty_factor": 1.50,
        "difficulty_penalty_factor": 1.20,
        "elevation_penalty_factor": 0.80,
        "limit_excess_penalty_factor": 2.00,
    },
    "intermediate": {
        "name": "Średniozaawansowany",
        "max_slope_percent": 25,
        "absolute_max_slope_percent": 70,
        "max_difficulty": 4,
        "max_elevation_gain_m": 700,
        "max_consecutive_steep": 1000,
        "preferred_elevation_per_hour": 250,
        "max_detour_ratio": 1.35,
        "max_acceptable_detour_ratio": 1.50,
        "max_reasonable_slope_percent": 100,
        "slope_penalty_factor": 0.80,
        "difficulty_penalty_factor": 0.60,
        "elevation_penalty_factor": 0.40,
        "limit_excess_penalty_factor": 1.00,
    },
    "advanced": {
        "name": "Zaawansowany",
        "max_slope_percent": 35,
        "absolute_max_slope_percent": 85,
        "max_difficulty": 5,
        "max_elevation_gain_m": 1200,
        "max_consecutive_steep": 1500,
        "preferred_elevation_per_hour": 400,
        "max_detour_ratio": 1.35,
        "max_acceptable_detour_ratio": 1.45,
        "max_reasonable_slope_percent": 100,
        "slope_penalty_factor": 0.35,
        "difficulty_penalty_factor": 0.25,
        "elevation_penalty_factor": 0.20,
        "limit_excess_penalty_factor": 0.40,
    },
    "expert": {
        "name": "Ekspert",
        "max_slope_percent": 50,
        "absolute_max_slope_percent": 100,
        "max_difficulty": 6,
        "max_elevation_gain_m": 0,
        "max_consecutive_steep": 0,
        "preferred_elevation_per_hour": 600,
        "max_detour_ratio": 1.35,
        "max_acceptable_detour_ratio": 1.45,
        "max_reasonable_slope_percent": 100,
        "slope_penalty_factor": 0.20,
        "difficulty_penalty_factor": 0.15,
        "elevation_penalty_factor": 0.10,
        "limit_excess_penalty_factor": 0.25,
    },
    "senior": {
        "name": "Senior",
        "max_slope_percent": 10,
        "absolute_max_slope_percent": 30,
        "max_difficulty": 2,
        "max_elevation_gain_m": 250,
        "max_consecutive_steep": 300,
        "preferred_elevation_per_hour": 120,
        "max_detour_ratio": 1.30,
        "max_acceptable_detour_ratio": 1.50,
        "max_reasonable_slope_percent": 100,
        "slope_penalty_factor": 1.80,
        "difficulty_penalty_factor": 1.40,
        "elevation_penalty_factor": 1.00,
        "limit_excess_penalty_factor": 2.40,
    },
}


def get_limits(experience_level, custom_limits=None):
    """
    Pobierz limity dla danego poziomu doświadczenia.
    
    Args:
        experience_level: str - jeden z kluczy EXPERIENCE_LIMITS
    
    Returns:
        dict - limity dla danego poziomu (lub intermediate jeśli nie znaleziony)
    """
    resolved_level = (
        experience_level
        if experience_level in EXPERIENCE_LIMITS
        else "intermediate"
    )
    limits = dict(EXPERIENCE_LIMITS[resolved_level])
    if custom_limits is not None:
        validate_custom_limits(custom_limits)
    if custom_limits:
        limits.update(custom_limits)
        limits["max_slope_percent"] = min(
            limits["max_slope_percent"], limits["absolute_max_slope_percent"],
        )
        limits["custom_limits"] = dict(custom_limits)
    limits["experience_level"] = resolved_level
    # Parametry modelu: dopuszczalny dodatkowy wysiłek przy dojściu do schroniska.
    limits.update({
        "shelter_preference_max_extra_ratio": 1.10,
        "shelter_preference_max_time_ratio": 1.15,
        "shelter_preference_max_extra_time_min": 20.0,
        "shelter_preference_max_extra_gain_m": 100.0,
    })
    # Bonus jest domyślnie wyłączony. Aktywuje go dopiero jawna preferencja
    # użytkownika, dzięki czemu schroniska nie zmieniają tras innych osób.
    limits["prefer_shelters"] = False
    limits["shelter_bonus_factor"] = 0.0
    limits["shelter_preference_radius_m"] = SHELTER_PREFERENCE_RADIUS_M
    return limits


def as_preference_bool(value):
    """Normalizuje wartość logiczną otrzymaną z JSON lub bazy danych."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on", "tak"}
    return bool(value)


def apply_shelter_preference(limits, prefer_shelters):
    configured_limits = dict(limits)

    enabled = as_preference_bool(prefer_shelters)

    configured_limits["prefer_shelters"] = enabled
    configured_limits["shelter_bonus_factor"] = (
        SHELTER_PREFERENCE_BONUS_FACTOR if enabled else 0.0
    )

    return configured_limits


ROUTE_PREFERENCE_CRITERIA = {
    "najkrótsza": "distance",
    "najkrotsza": "distance",
    "shortest": "distance",
    "distance": "distance",
    "najszybsza": "time",
    "fastest": "time",
    "time": "time",
    "najłatwiejsza": "difficulty",
    "najlatwiejsza": "difficulty",
    "easy": "difficulty",
    "easiest": "difficulty",
    "difficulty": "difficulty",
    "najmniejsze przewyższenie": "elevation",
    "najmniejsze przewyzszenie": "elevation",
    "elevation": "elevation",
}


def criterion_from_route_preference(route_preference, default="time"):
    """Mapuje zapisaną preferencję profilu na kryterium algorytmów."""
    if not isinstance(route_preference, str):
        return default
    normalized = route_preference.strip().lower()
    return ROUTE_PREFERENCE_CRITERIA.get(normalized, default)


def get_all_levels():
    """Zwróć listę wszystkich dostępnych poziomów doświadczenia"""
    return list(EXPERIENCE_LIMITS.keys())


def get_level_name(experience_level):
    """Pobierz polskojęzyczną nazwę poziomu"""
    limits = get_limits(experience_level)
    return limits.get("name", experience_level)
