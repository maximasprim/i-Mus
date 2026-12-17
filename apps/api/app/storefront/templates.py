"""Ready-made starting points for a shop's look and homepage. Pure data: applying one just fills the same theme and layout
settings a shop can edit by hand afterwards. Nothing here is industry-specific code; a template is a choice of preset, colour
and starter text. Every template is validated by the tests against the same rules as hand-made settings."""

TEMPLATES: dict[str, dict] = {
    "general_retail": {
        "label": "General retail", "about": "A clean all-round shop.",
        "theme": {"preset": "classic", "accent": "#1e3a8a", "tagline": "Quality products, fair prices", "grid_columns": 3},
        "layout": {
            "hero": {"headline": "Welcome to our shop", "subline": "Browse our range and order in minutes. Pay with M-Pesa.", "button_label": "Shop now", "button_href": "/"},
            "sections": [{"type": "all_products", "title": "Our products"}, {"type": "text", "heading": "Why shop with us", "body": "Clear prices, M-Pesa checkout and a shop you can contact."}],
            "nav": [{"label": "About", "href": "/pages/about"}, {"label": "Contact", "href": "/pages/contact"}],
            "footer_links": [{"label": "Shipping", "href": "/pages/shipping"}, {"label": "Returns", "href": "/pages/returns"}, {"label": "Privacy", "href": "/pages/privacy"}],
        },
    },
    "agriculture_groceries": {
        "label": "Agriculture and groceries", "about": "Warm colours for fresh produce and farm goods.",
        "theme": {"preset": "earthy", "accent": "#14532d", "tagline": "Fresh from the farm", "grid_columns": 3},
        "layout": {
            "hero": {"headline": "Fresh produce, delivered", "subline": "Order today and we bring it to your door.", "button_label": "See what is fresh", "button_href": "/"},
            "sections": [{"type": "banner", "text": "Delivery days and fees are shown at checkout.", "label": "", "href": ""}, {"type": "all_products", "title": "Fresh this week"}],
            "nav": [{"label": "About the farm", "href": "/pages/about"}, {"label": "Delivery", "href": "/pages/shipping"}],
            "footer_links": [{"label": "Returns", "href": "/pages/returns"}, {"label": "Contact", "href": "/pages/contact"}],
        },
    },
    "fashion": {
        "label": "Fashion", "about": "Light and modern, with room for photos.",
        "theme": {"preset": "modern", "accent": "#7c2d12", "tagline": "Style that fits you", "grid_columns": 4},
        "layout": {
            "hero": {"headline": "New arrivals", "subline": "Pick your size and colour, pay with M-Pesa.", "button_label": "Shop the collection", "button_href": "/"},
            "sections": [{"type": "all_products", "title": "The collection"}, {"type": "text", "heading": "Sizing and returns", "body": "Not the right fit? See our returns page for how exchanges work."}],
            "nav": [{"label": "About", "href": "/pages/about"}, {"label": "Returns", "href": "/pages/returns"}],
            "footer_links": [{"label": "Shipping", "href": "/pages/shipping"}, {"label": "Contact", "href": "/pages/contact"}],
        },
    },
    "electronics": {
        "label": "Electronics", "about": "Sharp and neutral, for specs and prices.",
        "theme": {"preset": "modern", "accent": "#0f172a", "tagline": "Genuine products, clear specs", "grid_columns": 4},
        "layout": {
            "hero": {"headline": "Tech you can trust", "subline": "Every product lists its details. Ask us before you buy.", "button_label": "Browse products", "button_href": "/"},
            "sections": [{"type": "all_products", "title": "All products"}, {"type": "text", "heading": "Warranty", "body": "Write your warranty terms on the Returns page and link them here."}],
            "nav": [{"label": "About", "href": "/pages/about"}, {"label": "Warranty and returns", "href": "/pages/returns"}],
            "footer_links": [{"label": "Shipping", "href": "/pages/shipping"}, {"label": "Terms", "href": "/pages/terms"}],
        },
    },
    "professional_supplies": {
        "label": "Professional supplies", "about": "Plain and businesslike, for trade customers.",
        "theme": {"preset": "classic", "accent": "#334155", "tagline": "Supplies for your business", "grid_columns": 2},
        "layout": {
            "hero": {"headline": "Supplies for professionals", "subline": "Reliable stock and clear prices. Ask us about bulk orders.", "button_label": "View the catalogue", "button_href": "/"},
            "sections": [{"type": "all_products", "title": "Catalogue"}, {"type": "text", "heading": "Bulk orders", "body": "Need larger quantities? Use the contact page and we will quote you."}],
            "nav": [{"label": "About", "href": "/pages/about"}, {"label": "Contact", "href": "/pages/contact"}],
            "footer_links": [{"label": "Terms of sale", "href": "/pages/terms"}, {"label": "Privacy", "href": "/pages/privacy"}],
        },
    },
}


def listing() -> list[dict]:
    return [{"key": k, "label": v["label"], "about": v["about"], "preset": v["theme"]["preset"], "accent": v["theme"]["accent"]} for k, v in TEMPLATES.items()]
