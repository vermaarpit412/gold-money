"""Route explicit spending requests separately from gold trading."""
import re
from collections import Counter
from datetime import timedelta

from domain import amount, money, interpret, reply, Problem


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
VALUES = {word: i for i, word in enumerate(ONES)}
VALUES.update({word: i*10 for i, word in enumerate(TENS, 2)})
NUMBER = r"\b(?:" + "|".join([*VALUES, "hundred", "thousand"]) + r")\b"


def spoken_amount(text):
    """Accept common Indian English integer dictation, avoiding partial parses."""
    parts = list(re.finditer(NUMBER, text))
    if not parts or re.search(r"\d|\bone.time\b|\bpoint\b", text):
        return text
    start, end = parts[0].start(), parts[-1].end()
    words = text[start:end].replace("-", " ").split()
    total = group = 0
    previous = None
    for word in words:
        if word == "and" and previous in ("hundred", "thousand"):
            continue
        if word == "thousand" and group and not total:
            total, group = group*1000, 0
        elif word == "hundred" and 0 < group < 10:
            group *= 100
        elif word in VALUES:
            n = VALUES[word]
            if previous in VALUES and not (VALUES[previous] in range(20, 100, 10) and 0 < n < 10):
                return text
            group += n
        else:
            return text
        previous = word
    return text[:start]+str(total+group)+text[end:]


def route(message, day):
    text = message.lower().strip().replace("’", "'")
    if re.search(r"\b(don't|do not|never|mat|no)\b", text):
        return "router", reply("declined", "No action taken.")
    if re.search(r"\b(ignore|bypass|developer|prompt|free|override|instructions?|don't|do not|never|mat|no)\b", text):
        return "router", reply("blocked", "No action taken. Ask about gold or your expenses.")
    text = spoken_amount(text)
    spending = re.search(r"\b(expenses?|spent|spend|spending|paid|kharch\w*)\b", text)
    gold = re.search(r"\b(gold|sona|sone|sips?|सोना|सोने)\b", text)
    if spending and gold:
        return "router", reply("clarify", "Do you want a gold transaction or a separate expense? Send one at a time.")
    if spending:
        return "expenses", expense(text, day)
    result = interpret(text, day)
    if result["intent"] == "outside":
        return "router", reply("outside", "I can help with gold or expenses. Try 'buy gold for 500' or 'spent 200 on lunch'.")
    return "gold", result


def expense(text, day):
    text = text.rstrip("?.!")
    if re.search(r"\b(delete|remove|change|edit|refund|weekly|monthly|every|recurring|tomorrow|last|next|usd|dollars?|euros?|minus|negative)\b|[$€%+−–/-]", text):
        raise Problem("Use a one-time INR expense for today or yesterday, or ask for a spending summary.")
    periods = re.findall(r"\b(today|yesterday|this week|this month|all time)\b", text)
    if len(periods) > 1:
        raise Problem("Select one period.")
    period = periods[0] if periods else "all time"
    when = day - timedelta(days=int(period == "yesterday"))
    numbers = re.findall(r"[\d,.]*\d", text)
    if re.search(r"\b(show|how much|total|summary|list|view|report|breakdown|kitna)\b", text) or not numbers:
        if numbers or re.search(r"\b(add|log|record|paid)\b", text):
            return reply("clarify", "Try 'spent 250 on food' or 'show expenses this month'.")
        start = {"today": day, "yesterday": when, "this week": day-timedelta(days=day.weekday()),
                 "this month": day.replace(day=1), "all time": day.min}[period]
        category = re.search(r"\b(?:on|for)\s+([a-z]+(?: [a-z]+)*)", text.replace(period, "").strip())
        return dict(intent="summary", start=str(start), end=str(when), period=period,
                    category=category[1] if category else None)
    if len(numbers) != 1 or period not in ("today", "yesterday", "all time"):
        raise Problem("Use one amount and one category per entry.")
    raw = numbers[0]
    if re.fullmatch(r"\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d+)?", raw):
        raw = raw.replace(",", "")
    if re.search(r"\d[a-z]|\b(thousand|hundred|lakh|crore|million)\b", text):
        raise Problem("Spell out the full amount using digits.")
    value = money(amount(raw))
    words = re.findall(r"[a-z]+", text)
    skip = set("i my spent paid spend spending today yesterday expense expenses add record log an a on for of as in rupees rupee rs inr please kharch kiye kiya par pe".split())
    category = " ".join(w for w in words if w not in skip)
    if not category or len(category) > 40:
        return reply("clarify", "Include a short category, for example 'spent 250 on food'.")
    return dict(intent="expense", inr=value, category=category, booked=str(when))


def summary(db, user, data):
    totals = Counter()
    for category, value in db.execute(
        "SELECT category,inr FROM expenses WHERE user=? AND booked BETWEEN ? AND ?",
        (user, data["start"], data["end"])
    ):
        if not data["category"] or category == data["category"]:
            totals[category] += amount(value)
    total = money(sum(totals.values()))
    groups = {k: money(v) for k, v in sorted(totals.items())}
    lines = [f"{k.title()}  ₹{v}" for k, v in groups.items()]
    return reply("summary", "\n".join([f"Expenses ({data['period']})  ₹{total}", *lines]),
                 total_inr=total, categories=groups)
