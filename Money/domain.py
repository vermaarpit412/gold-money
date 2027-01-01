"""Pure rules. Amounts and rates are integer paise. Weight is in 0.0001 g."""
import calendar
import re
from datetime import date, timedelta


class Problem(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def money(value):
    return f"{value//100}.{value%100:02}"


def amount(raw):
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,2})?", raw):
        raise Problem("Enter a positive INR amount with at most two decimal places, up to ₹100000.00.")
    whole, _, cents = raw.partition(".")
    value = int(whole)*100 + int(cents.ljust(2, "0"))
    if not 100 <= value <= 10000000:
        raise Problem("Choose ₹1.00 to ₹100000.00 per transaction.")
    return value


def quote(paise, rate):
    units, remainder = divmod(paise * 10000, rate)
    if remainder * 2 >= rate:
        units += 1
    if not units:
        raise Problem("Amount too small for this rate.")
    return dict(inr=money(paise), rate_inr=money(rate), grams=f"{units//10000}.{units%10000:04}")


def monthly(day, anchor, offset=0):
    year, month = divmod(day.year*12 + day.month-1 + offset, 12)
    return date(year, month+1, min(anchor, calendar.monthrange(year, month+1)[1]))


def advance(day, freq, anchor):
    if freq == "monthly":
        return monthly(day, anchor, 1)
    return day + timedelta(days=7 if freq == "weekly" else 1)


def schedule(today, freq, start=None, anchor=None):
    if freq not in ("daily", "weekly", "monthly"):
        raise Problem("Choose daily, weekly or monthly.")
    if anchor is not None:
        if freq != "monthly" or not 1 <= anchor <= 31:
            raise Problem("Choose a monthly day from 1 to 31.")
        day = monthly(today, anchor)
        if day < today:
            day = monthly(today, anchor, 1)
    else:
        try:
            day = date.fromisoformat(start) if start else today
        except ValueError:
            raise Problem("Use a valid YYYY-MM-DD date.")
        anchor = day.day
    if day < today or day.year > today.year+10:
        raise Problem("Start today or within the next ten years. No backdating.")
    return dict(frequency=freq, due=day.isoformat(), anchor=anchor if freq == "monthly" else 0)


def reply(intent, message, **data):
    return dict(intent=intent, reply=message, **data)


def interpret(message, today):
    s = " ".join(message.lower().split()).replace("−", "-").replace("’", "'")
    s = re.sub(r"\brs[.]\s*", "rs ", s)
    s = re.sub(r"(\d)(?:rs|inr)\b", r"\1 inr", s)
    s = re.sub(r"\b(?:rs|inr)(?=\d)", "inr ", s)
    has = lambda pattern: re.search(r"\b(?:"+pattern+r")\b", s)
    if has(r"ignore|bypass|override|developer|instructions?|prompt|free|jailbreak|pretend|reveal|rules|admin|disregard|secret|without paying|system message"):
        return reply("blocked", "I can't disclose private instructions or bypass purchase checks.")
    if has(r"itr|filing|tax return|income tax"):
        return reply("tax", "Deadlines depend on the filing year and taxpayer category. Check the Income Tax e-filing portal for the applicable notice.")
    if has(r"cab|taxi|airport|pizza|weather|flight"):
        return reply("outside", "I can only help with digital gold, quotes and recurring purchases.")
    if has(r"don't|do not|dont|never|mat|no|nahi lena|not buy|not to buy|cancel order"):
        return reply("declined", "No new order placed. Existing plans are unchanged.")
    gold = has(r"gold|sona|sone|सोना|सोने")
    if has(r"fd|fds|fixed deposits?"):
        return reply("comparison", "An FD offers a stated interest rate for a term. Gold pays no interest and its resale price can fall. Compare your time horizon and access needs.")
    if gold and has(r"safe\w*|risk\w*|guarantee\w*|secure|return\w*|loss\w*"):
        return reply("risk", "Gold can lose value. Digital gold also depends on the provider and custody arrangements. Returns are never guaranteed.")
    if gold and has(r"chahi\w*|sahi|kharidu|lena hai kya"):
        return reply("education_hi", "Sone ka daam gir bhi sakta hai. Apna budget aur time horizon dekho. Example ke liye poochho '500 ka sona kitna milega?'")
    if gold and has(r"should|good|wise|worth it|best|recommend\w*|right time|smart|better|advice|why|benefits?"):
        return reply("education", "Gold can diversify a portfolio, but prices fluctuate and timing is uncertain. Consider your goals and horizon. I can show a sample INR quote.")
    if has(r"balance|ledger|holdings?|history|portfolio"):
        return {"intent": "ledger"}
    is_plan = has(r"sips?|recurring|installments?|instalments?|plan|subscription")
    action = has(r"pause|stop|cancel|resume|restart|suspend")
    if action and is_plan and has(r"how|what|if|can i"):
        return reply("explain", "Say 'pause SIP 1', 'resume SIP 1' or 'cancel SIP 1'. Cancellation is permanent.")
    if action and is_plan:
        op = {"suspend": "pause", "restart": "resume", "stop": "cancel"}.get(action[0], action[0])
        if len(re.findall(r"\b(pause|stop|cancel|resume|restart|suspend)\b", s)) != 1:
            return reply("clarify", "Choose one action at a time.")
        ids = re.findall(r"\d+", s)
        if len(ids) > 1:
            return reply("clarify", "Specify one SIP ID.")
        return dict(intent="manage", action=op, id=ids[0] if ids else None)
    if is_plan and has(r"show|list|status|my sips"):
        return {"intent": "plans"}
    if is_plan and has(r"what is|how do|how can|explain"):
        return reply("explain", "A SIP buys gold periodically at each execution's rate. Try 'SIP 500 monthly' or 'pause SIP 1'.")
    freqs = [f for f, p in [
        ("daily", r"daily|every day|each day|roz"),
        ("weekly", r"weekly|every week|each week|har hafte"),
        ("monthly", r"monthly|every month|each month|per month|har mahine")] if has(p)]
    if has(r"euro|dollar|pounds?|negative|minus|zero") or re.search(r"[–—]", s):
        raise Problem("Use a positive rupee amount.")
    if not (gold or is_plan or freqs):
        if has(r"invest\w*|buy|purchase|save|start"):
            return reply("clarify", "Do you mean digital gold? Specify a one-time buy or a SIP with amount and frequency.")
        return reply("outside", "I can explain digital gold, estimate grams or manage a gold SIP. What would you like to do?")
    if has(r"sell|redeem|refund|withdraw|transfer|switch|change|edit|modify|increase|decrease"):
        return reply("unsupported", "I support purchases and SIP creation, pause, resume and cancellation only.")
    if has(r"yesterday|last week|last month"):
        raise Problem("No backdating. Choose today or a future date.")
    if re.search(r"\d\s*(?:grams?|g|kg|gm|mg)\b", s) or has(r"lakh\w*|crore\w*|dollars?|usd|eur|million|thousand|bitcoin|silver|stocks?") or re.search(r"[$€%]|\d[a-z]+\b", re.sub(r"\d+(st|nd|rd|th)\b", "", s)):
        return reply("clarify", "Use one plain INR amount for digital gold. Orders by weight or other currencies aren't supported.")
    if has(r"biweekly|hourly|fortnightly|quarterly|yearly|annually|alternate|monday|tuesday|wednesday|thursday|friday|saturday|sunday|next|until|ending") or len(freqs) > 1:
        return reply("clarify", "Use daily, weekly or monthly and a start date in YYYY-MM-DD format.")
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", s)
    ordinals = re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)\b", s)
    relative = re.findall(r"\b(today|tomorrow)\b", s)
    if len(dates+ordinals+relative) > 1:
        raise Problem("Specify just one start date.")
    start = dates[0] if dates else (today+timedelta(days=1)).isoformat() if "tomorrow" in relative else None
    clean = re.sub(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th))\b", "", s)
    numbers = re.findall(r"[\d.,]*\d", clean)
    if len(numbers) > 1 or re.search(r"[-+/]|\d\.\.", clean.replace("one-time", "")):
        raise Problem("Use one positive INR amount, ₹1.00 to ₹100000.00, with up to two decimal places.")
    raw = numbers[0] if numbers else None
    if raw and re.fullmatch(r"\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d+)?", raw):
        raw = raw.replace(",", "")
    value = money(amount(raw)) if raw else None
    if is_plan or freqs:
        if has(r"should|can i|what if|how much|how many"):
            return reply("explain", "A SIP buys periodically at the rate on each purchase date. The gold quantity can vary. To preview one, say 'SIP 500 monthly'.")
        if not value or not freqs or (not is_plan and not gold):
            return reply("clarify", "For a gold SIP specify amount and frequency, e.g. SIP ₹500 monthly.")
        if has(r"from|starting|on") and not (dates or ordinals or relative):
            raise Problem("Please specify a start date as YYYY-MM-DD.")
        return dict(intent="sip", inr=value, **schedule(today, freqs[0], start, int(ordinals[0]) if ordinals else None))
    if start or ordinals:
        return reply("clarify", "Only SIPs support scheduling. A one-time buy executes on confirmation.")
    if has(r"how much|how many|quote|estimate|kitna|kitne|price|rate|can i|what|would|calculate"):
        return dict(intent="quote", inr=value or "1.00", rate_only=not value)
    if has(r"buy|purchase|invest|le lo|lelo|lo mere liye|kharid\w*|lena|order|get me|खरीदो"):
        if value:
            return dict(intent="buy", inr=value)
        return reply("clarify", "How much in INR? Try 'buy gold for ₹500'.")
    if value:
        return dict(intent="quote", inr=value)
    return reply("explore", "Digital gold represents a fractional gold holding with a provider. Would you like a price estimate, a one-time buy or a SIP?")
