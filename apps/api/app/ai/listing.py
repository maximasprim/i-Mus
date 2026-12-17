"""Product Listing Assistant: builds the prompt from shop-supplied facts. Output is a suggestion only; nothing here
saves a product."""

from app.ai import rules

TONES = {"friendly": "warm and friendly", "professional": "clear and professional", "playful": "light and playful"}
LANGUAGES = {"en": "English", "sw": "Swahili"}


def build_prompt(
    *, name: str, notes: str, category: str | None, attributes: dict[str, str], current_description: str | None,
    tone: str, language: str, improve: bool,
) -> tuple[str, str]:
    facts = [f"Name: {name}"]
    if category:
        facts.append(f"Category: {category}")
    for k, v in list(attributes.items())[:20]:
        facts.append(f"{k}: {v}")
    if notes:
        facts.append(f"Seller notes: {notes}")
    if improve and current_description:
        facts.append(f"Current description: {current_description}")
    block = rules.fence_untrusted("\n".join(facts), 3000)
    task = (
        "Improve the product listing below, keeping every fact the seller gave."
        if improve else "Write a product listing from the facts below, using only those facts."
    )
    user = (
        f"{task} Write in {LANGUAGES[language]} in a {TONES[tone]} tone. "
        'Return JSON with exactly these keys: "title" (max 120 characters), "description" (plain text, short paragraphs), '
        '"seo_title" (max 70), "seo_description" (max 160), "tags" (up to 10 short lowercase words), "keywords" (up to 15 search phrases).\n'
        f"{block}"
    )
    return rules.SYSTEM_RULES, user
