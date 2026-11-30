"""Location tags for the board's location filter.

Every Indian job gets one or more tags:
    bangalore, chennai, coimbatore, hyderabad  (the main cities)
    other                                       (anywhere else in India, or remote for India)
Jobs outside India get no tags and are dropped when india_only is on.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CITY_ALIASES: dict[str, list[str]] = {
    "bangalore": ["bangalore", "bengaluru", "bengalooru", "bangaluru", "blr", "whitefield", "electronic city",
                  "manyata", "marathahalli", "koramangala", "hsr layout", "outer ring road", "bellandur"],
    "chennai": ["chennai", "madras", "sholinganallur", "siruseri", "guindy", "taramani", "perungudi",
                "ambattur", "porur", "omr chennai"],
    "coimbatore": ["coimbatore", "kovai", "cbe"],
    "hyderabad": ["hyderabad", "secunderabad", "hitec city", "hitech city", "gachibowli", "madhapur",
                  "kondapur", "nanakramguda", "financial district hyderabad", "hyd"],
}
# States of the main cities: not a reason on their own to add "other" when the city is named.
CITY_STATES = {"bangalore": ["karnataka", "ka"], "chennai": ["tamil nadu", "tamilnadu", "tn"],
               "coimbatore": ["tamil nadu", "tamilnadu", "tn"], "hyderabad": ["telangana", "ts", "tg"]}

OTHER_INDIA = [
    "pune", "mumbai", "navi mumbai", "thane", "delhi", "new delhi", "ncr", "delhi ncr", "noida", "greater noida",
    "gurugram", "gurgaon", "faridabad", "ghaziabad", "kolkata", "calcutta", "ahmedabad", "gandhinagar", "vadodara",
    "baroda", "surat", "kochi", "cochin", "trivandrum", "thiruvananthapuram", "kozhikode", "calicut", "jaipur",
    "indore", "bhopal", "chandigarh", "mohali", "panchkula", "nagpur", "nashik", "aurangabad", "vizag",
    "visakhapatnam", "vijayawada", "bhubaneswar", "mysuru", "mysore", "mangalore", "mangaluru", "hubli",
    "madurai", "trichy", "tiruchirappalli", "salem", "erode", "tirupur", "vellore", "pondicherry", "puducherry",
    "lucknow", "kanpur", "patna", "ranchi", "raipur", "dehradun", "guwahati", "goa", "panaji", "jamshedpur",
    "karnataka", "tamil nadu", "telangana", "maharashtra", "kerala", "haryana", "uttar pradesh", "gujarat",
    "andhra pradesh", "west bengal", "rajasthan", "madhya pradesh", "punjab", "odisha", "assam",
]
FOREIGN = re.compile(
    r"\b(united states|usa|u\.s\.|us remote|remote us|united kingdom|uk|england|london|ireland|dublin|canada|"
    r"toronto|vancouver|germany|berlin|munich|france|paris|spain|madrid|netherlands|amsterdam|poland|warsaw|"
    r"krakow|romania|czech|prague|portugal|lisbon|italy|milan|sweden|stockholm|switzerland|zurich|europe|emea|"
    r"latam|mexico|brazil|argentina|colombia|australia|sydney|melbourne|new zealand|singapore|malaysia|"
    r"kuala lumpur|philippines|manila|indonesia|jakarta|vietnam|thailand|bangkok|japan|tokyo|china|shanghai|"
    r"beijing|hong kong|taiwan|korea|seoul|israel|tel aviv|uae|dubai|abu dhabi|saudi|riyadh|qatar|doha|egypt|"
    r"cairo|south africa|nigeria|kenya|new york|san francisco|seattle|austin|boston|chicago|atlanta|denver|"
    r"dallas|los angeles|california|texas|washington|virginia|new jersey|massachusetts|florida|"
    r"pakistan|sri lanka|colombo|bangladesh|dhaka|nepal)\b", re.I)
URL_INDIA = re.compile(r"(india|bangalore|bengaluru|chennai|hyderabad|coimbatore|pune|mumbai|delhi|gurgaon|"
                       r"gurugram|noida|kolkata|en-in|/in/|[?&](q?country|location)=(in|ind|india)\b|"
                       r"\.co\.in|\.in(/|$)|darwinbox\.in|keka\.com)", re.I)


def _has(text: str, word: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text) is not None


@dataclass
class Place:
    india: bool | None      # True = India, False = abroad, None = cannot tell
    tags: list[str]
    remote: bool


def city_tags(text: str) -> list[str]:
    t = text.lower()
    return [city for city, names in CITY_ALIASES.items() if any(_has(t, n) for n in names)]


def analyse(location: str, country: str | None = None, source_url: str = "", description: str = "") -> Place:
    t = " ".join((location or "").lower().split())
    remote = bool(re.search(r"\b(remote|work from home|wfh|anywhere)\b", t))
    tags = city_tags(t)
    # what is left after removing the main cities and their states
    rest = t
    for c in tags:
        for n in CITY_ALIASES[c] + CITY_STATES[c]:
            rest = re.sub(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", " ", rest)
    other_place = any(_has(rest, p) for p in OTHER_INDIA)
    says_india = _has(t, "india") or _has(t, "ind") or (country or "").upper() in ("IN", "IND", "INDIA")
    foreign_country = bool(country) and (country or "").upper() not in ("IN", "IND", "INDIA")
    foreign_text = bool(FOREIGN.search(rest))

    if tags or other_place:
        india = True
    elif says_india:
        india = True
    elif foreign_country or foreign_text:
        india = False
    elif not t or remote:
        # nothing usable in the location: use hints from the careers page address or the description
        url_hint = bool(URL_INDIA.search(source_url or ""))
        desc_tags = city_tags(description[:1500]) if description else []
        if desc_tags and not remote:
            return Place(True, desc_tags, remote)
        india = True if url_hint or (description and _has(description[:1500].lower(), "india")) else None
        if india and not remote:
            url_city = city_tags(source_url.replace("-", " ").replace("/", " "))
            if url_city:
                return Place(True, url_city, remote)
    else:
        india = None

    if not india:
        return Place(india, [], remote)
    if other_place or not tags:
        tags = tags + ["other"]
    return Place(True, tags, remote)
