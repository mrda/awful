"""Canonical venue names.

Squiggle has used different names for the same ground over time (sponsor names and
naming inconsistencies). Map them to one name so per-ground records are complete.
"""

ALIASES: dict[str, str] = {
    "Marvel Stadium": "Docklands",
    "Optus Stadium": "Perth Stadium",
    "GMHBA Stadium": "Kardinia Park",
    "University of Tasmania Stadium": "York Park",
    "UNSW Canberra Oval": "Manuka Oval",
    "Mars Stadium": "Eureka Stadium",
    "Adelaide Arena at Jiangwan Stadium": "Jiangwan Stadium",
}


def canonical(name: str) -> str:
    return ALIASES.get(name, name)
