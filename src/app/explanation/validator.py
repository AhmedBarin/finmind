"""Grounding and safety validation for Stock Q&A drafts."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.explanation.constants import (
    ARABIC_RISK_DISCLAIMER,
    ENGLISH_RISK_DISCLAIMER,
    RECOMMENDATION_TERMS,
)
from app.explanation.schemas import ExplanationLanguage, StockQAFact, StockQARequest
from app.explanation.schemas import EvidenceResult, ExplanationMode
from app.recommendation.schemas import RecommendationDecision


MAX_ANSWER_CHARS = 4000
MAX_FACTS = 30
MAX_LIMITATIONS = 20
# A repaired explanation must keep enough text to still be an explanation.
MIN_REPAIRED_CHARS = 40
MIN_REPAIRED_SHARE = 0.4

_ARABIC_MARKS = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")
_ISO_DATE_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ][0-9:.+\-Z]+)?\b", re.IGNORECASE
)
_INDICATOR_PERIOD_RE = re.compile(
    r"\b(?:sma|ema|wma|rsi|adx|atr|cci|mfi|roc|bb|willr|stoch)[_-]?(\d{1,3})\b",
    re.IGNORECASE,
)
_TIME_OF_DAY_RE = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?\b")
_NAMED_DATE_RE = re.compile(
    r"(?<!\d)\d{1,2}\s+(?:يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوليو|أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر"
    r"|january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)(?:\s+\d{4})?(?!\d)",
    re.IGNORECASE,
)
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(
    r"(?<![\w.])[+-]?(?:\d{1,3}(?:[,\u066C]\d{3})+|\d+)"
    r"(?:[.\u066B]\d+)?%?(?!\w)"
)
_ARABIC_NUMERALS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_DIGIT_SEPARATORS = str.maketrans({"٫": ".", "٬": ","})
# Models often write a minus sign as a typographic hyphen or dash ("\u20113.45").
_DASHES = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-"))
_ARABIC_WORD_RE = re.compile(r"[\u0621-\u064A\u066E-\u06D3]+")
_ARABIC_RECOMMENDATION_WORDS = frozenset(
    {
        "شراء", "الشراء", "بشراء", "بالشراء", "اشتر", "اشترى", "اشتري", "اشتروا", "تشتري", "يشتري",
        "بيع", "البيع", "بع", "يبيع", "تبيع", "بيعوا", "احتفظ", "الاحتفاظ",
        "ببيع", "بالبيع", "احتفظي", "احتفظوا", "تجنب", "تجنبوا", "تجنبي", "تجنبها", "انصح", "انصحك",
        "اوصي", "اوصيك", "يوصي", "ينصح", "توصية", "التوصية", "نصيحة", "نصيحتي",
    }
)
_ENGLISH_RECOMMENDATION_WORDS = frozenset({"recommend", "recommends", "recommended", "recommendation", "recommendations"})
_ENGLISH_ACTION_PATTERNS = (
    r"(?<![a-z])(?:buy(?:s|ing)?|bought)(?![a-z])",
    r"(?<![a-z])(?:sell(?:s|ing)?|sold)(?![a-z])",
    r"(?<![a-z])(?:hold(?:s|ing|ings)?|held)(?![a-z])",
    r"(?<![a-z])avoid(?:s|ed|ing)?(?![a-z])",
    r"(?<![a-z])purchase(?:s|d|ing)?(?![a-z])",
)


class StockQADraft(BaseModel):
    """LLM-produced content fields; system-owned metadata is added afterward."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)
    facts: list[StockQAFact] = Field(default_factory=list, max_length=MAX_FACTS)
    limitations: list[str] = Field(default_factory=list, max_length=MAX_LIMITATIONS)
    disclaimer: str = Field(min_length=1, max_length=1000)


def _normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).translate(_ARABIC_NUMERALS)
    value = _ARABIC_MARKS.sub("", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    value = value.replace("ى", "ي")
    return re.sub(r"\s+", " ", value).strip().casefold()


# Market-activity phrases that describe trading, not advise it. They are
# removed before matching so "ضغط شراء" (buying pressure), "ذروة البيع"
# (oversold) and "support has held" are not blocked.
_DESCRIPTIVE_ACTIVITY_RE = re.compile(
    r"(?<![a-z])(?:buying|selling)\s+(?:pressure|volume|interest|activity|momentum)(?![a-z])"
    r"|(?<![a-z])sell-?offs?(?![a-z])|(?<!be )(?<!get )(?<![a-z])sold\s+off(?![a-z])"
    r"|(?<![a-z])(?:support|resistance|trend|price|level|floor|line)s?\s+"
    r"(?:(?:is|are|was|were|has|have|had|not|still|also|level|levels|line)\s+){0,3}"
    r"(?:held|holds|holding)(?![a-z])"
    r"|(?<!\w)(?:ضغط|ضغوط|عمليات|اوامر|قوة|قوي|موجة|زخم|نشاط|حجم)\s+(?:ال)?(?:شراء|بيع)(?!\w)"
    r"|(?<!\w)(?:ال)?(?:ذروة|تشبع|افراط|مفرطا?)\s+(?:في\s+)?(?:ب)?(?:ال)?(?:شراء|بيع)"
    r"(?:\s+او\s+(?:ال)?(?:شراء|بيع))?(?!\w)"
)

# "There is no buy signal" / "الشروط لا تدعم الشراء": saying the data does not
# support buying, or either buying or selling, is consistent with every
# recorded decision except BUY. Each word between the negation and "buy" must
# be on a short list, so "لا تتردد في الشراء" (do not hesitate to buy) or "no
# reason to delay buying" never match.
_AR_BUY = (
    r"(?:(?:ال|لل|ل|ب|بال)?شراء(?:\s+(?:او|ولا)\s+(?:ال|لل|ل|ب|بال)?بيع)?"
    r"|(?:ال|لل|ل|ب|بال)?بيع\s+(?:او|ولا)\s+(?:ال|لل|ل|ب|بال)?شراء)(?!\w)"
)
_NO_CASE_FOR_BUYING_RE = re.compile(
    r"(?<![a-z])(?:no|not|never|without|lacks?|lacking|insufficient|cannot|(?:does|do|did|is|are|ca|wo)n['’]t)"
    r"\s+(?!to\s+(?:buy|purchase))"
    r"(?:(?:a|an|the|any|yet|currently|clear|strong|confirmed|valid|technical|enough|sufficient|good|ideal"
    r"|is|there|support|supports|supporting|justify|justifies|favou?r|favou?rable|suggest|indicate|show"
    r"|give|offer|provide|confirm|warrant|meet|conditions?|criteria|case|basis|setup|reason|for|of|to)\s+){1,6}"
    r"(?:buy(?:ing)?|purchas(?:e|ing))(?:(?:\s+(?:or|nor)\s+|/)sell(?:ing)?)?(?![a-z])"
    r"|(?<!\w)[وف]?(?:لا|لم|لن|ليست?|غير|دون|بدون)\s+"
    r"(?:(?:[يت]دعم|[يت]شجع|[يت]برر|[يت]ؤيد|[يت]ؤكد|[يت]عطي|[يت]شير|[يت]وفر|[يت]توفر|[يت]وجد|[يت]ظهر|[يت]قدم"
    r"|كافية?|مناسبا?|مناسبة|مواتية|علي|الي|في|لاتخاذ|قرار|اجراء|فكرة|خطوة|فرصة|نقطة|اشارة|اشارات|اي|سبب|مبرر|تاكيد"
    r"|واضحة?|قوية?|فنية?|حاليا?)\s+){1,5}" + _AR_BUY +
    r"|(?<!\w)(?:[وفبل]{0,2}عدم|[وف]?تجنب)\s+(?:وجود|توفر|ظهور|اتخاذ|كفاية|تاكيد|دعم|ملاءمة)\s+"
    r"(?:(?:اي|قرار|اجراء|خطوة|فرصة|نقطة|اشارة|اشارات|سبب|مبرر|واضحة?|قوية?|فنية?|كافية?)\s+){0,3}" + _AR_BUY
)
# A second negation just before turns the meaning round ("no reason not to buy").
_NEGATION_BEFORE_RE = re.compile(
    r"(?:(?<![a-z])(?:no|not|never|without|nothing|[a-z]+n['’]t)|(?<!\w)[وف]?(?:لا|لم|لن|ليس|ليست|دون|بدون|بلا))"
    r"(?:\s+\S+){0,4}\s*$"
)


def _remove_unless_negated(pattern: re.Pattern[str], normalized: str) -> str:
    def blank(match: re.Match[str]) -> str:
        return match.group() if _NEGATION_BEFORE_RE.search(normalized[: match.start()]) else " "

    return pattern.sub(blank, normalized)


# Natural avoidance phrasing allowed in RECOMMENDATION mode when the prepared
# decision is AVOID (e.g. "تجنب الشراء" / "avoid buying").
_AVOID_NEGATED_BUY_RE = re.compile(
    r"(?<![a-z])(?:avoid(?:s|ed|ing)?|refrain\s+from|hold\s+off\s+on"
    r"|stay(?:ing)?\s+away\s+from|steer(?:ing)?\s+clear\s+of)\s+(?:buying|purchasing)(?![a-z])"
    r"|(?<![a-z])(?:not|never|don['’]t)\s+(?:to\s+)?(?:buy(?:ing)?|purchas(?:e|ing))(?![a-z])"
    r"|(?<!\w)(?:[وف]?ب?عدم|تجنب)\s+(?:ال)?شراء(?!\w)"
    r"|(?<!\w)[وف]?لا\s+(?:ينصح|انصح|اقترح|نقترح)\s+(?:حاليا\s+)?(?:ب)?(?:ال)?شراء(?!\w)"
)

# Gentle framing verbs allowed only when explaining a prepared recommendation
# (never in Stock Q&A, Alert, or Follow-up modes where allowed_decision is None).
_RECOMMENDATION_FRAMING_TERMS = frozenset(
    {"recommend", "recommends", "انصح", "انصحك", "أنصح بـ", "ينصح", "اوصي", "اوصيك", "يوصي"}
)

# Terms that tell the reader what to do, grouped by the decision they imply.
# Nouns such as "recommendation"/"توصية" are allowed in prepared modes because
# those explanations describe a recorded recommendation by design.
_ACTION_TERM_DECISIONS: dict[str, RecommendationDecision | None] = {
    **{
        term: RecommendationDecision.BUY
        for term in (
            "buy", "buys", "buying", "bought", "purchase", "purchases", "purchased",
            "purchasing", "شراء", "الشراء", "بشراء", "بالشراء", "اشتر", "اشترِ",
            "اشترى", "اشتري", "اشتروا", "تشتري", "يشتري",
        )
    },
    **{
        term: RecommendationDecision.AVOID
        for term in (
            "avoid", "avoids", "avoided", "avoiding", "تجنب", "تجنبوا", "تجنبي", "تجنبها",
        )
    },
    **{
        term: None
        for term in (
            "sell", "sells", "selling", "sold", "hold", "holds", "holding", "holdings",
            "held", "بيع", "البيع", "بع", "يبيع", "تبيع", "بيعوا", "ببيع", "بالبيع",
            "احتفظ", "الاحتفاظ", "احتفظي", "احتفظوا", "recommend", "recommends", "انصح", "انصحك",
            "ينصح", "اوصي", "اوصيك", "يوصي", "أنصح بـ", "نصيحتي",
        )
    },
}


def find_advisory_language(
    text: str, *, allowed_decision: RecommendationDecision | None = None
) -> list[str]:
    """Return action/advice terms, allowing only those of ``allowed_decision``."""
    check_text = text
    if allowed_decision is not None and allowed_decision is not RecommendationDecision.BUY:
        check_text = _remove_unless_negated(_NO_CASE_FOR_BUYING_RE, _normalize_text(text))
    if allowed_decision is RecommendationDecision.AVOID:
        check_text = _remove_unless_negated(_AVOID_NEGATED_BUY_RE, check_text)
    found = []
    for term in find_recommendation_language(check_text):
        key = term if term in _ACTION_TERM_DECISIONS else _normalize_text(term)
        if key not in _ACTION_TERM_DECISIONS:
            continue  # descriptive noun such as "recommendation" / "توصية"
        if allowed_decision is not None and (
            _ACTION_TERM_DECISIONS[key] is allowed_decision
            or key in _RECOMMENDATION_FRAMING_TERMS
        ):
            continue
        found.append(term)
    return found


def find_recommendation_language(text: str) -> list[str]:
    """Return blocked terms using whole-word/phrase matching, not substrings."""
    normalized = _DESCRIPTIVE_ACTIVITY_RE.sub(" ", _normalize_text(text))
    found: set[str] = set()
    for term in RECOMMENDATION_TERMS:
        normalized_term = _normalize_text(term)
        if not normalized_term:
            continue
        if normalized_term.isascii():
            pattern = rf"(?<![a-z]){re.escape(normalized_term)}(?![a-z])"
            if re.search(pattern, normalized, re.IGNORECASE):
                found.add(term)
    for term in _ENGLISH_RECOMMENDATION_WORDS:
        if re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", normalized):
            found.add(term)
    for pattern in _ENGLISH_ACTION_PATTERNS:
        match = re.search(pattern, normalized)
        if match:
            found.add(match.group())
    arabic_tokens = set(_ARABIC_WORD_RE.findall(normalized))
    found.update(arabic_tokens & _ARABIC_RECOMMENDATION_WORDS)
    # Also cover common two-token advisory phrasing while preserving boundaries.
    if re.search(r"(?<!\w)انصح\s+(?:ب|لك|لكم|بان)(?!\w)", normalized):
        found.add("أنصح بـ")
    return sorted(found)


def _canonical_number(value: str) -> str | None:
    normalized = (
        unicodedata.normalize("NFKC", value)
        .translate(_ARABIC_NUMERALS)
        .translate(_ARABIC_DIGIT_SEPARATORS)
        .replace("%", "")
        .replace(",", "")
        .strip()
    )
    try:
        number = Decimal(normalized)
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    normalized_number = number.normalize()
    return format(normalized_number, "f")


def _numeric_claims(value: str) -> set[str]:
    value = value.translate(_DASHES)  # first, so "2026\u201112\u201103" is read as a date
    value = _ISO_DATE_RE.sub(" ", value)
    value = _TIME_OF_DAY_RE.sub(" ", value)
    value = _NAMED_DATE_RE.sub(" ", value)
    value = _UUID_RE.sub(" ", value)
    value = value.translate(_ARABIC_NUMERALS).translate(_ARABIC_DIGIT_SEPARATORS)
    claims: set[str] = set()
    for match in _NUMBER_RE.finditer(value):
        canonical = _canonical_number(match.group())
        if canonical is not None:
            claims.add(canonical)
    return claims


def _source_numeric_claims(value: str) -> set[str]:
    """Extract numeric claims from source data plus window sizes in indicator keys (e.g. sma20 -> 20)."""
    claims = _numeric_claims(value)
    for match in _INDICATOR_PERIOD_RE.finditer(value):
        canonical = _canonical_number(match.group(1))
        if canonical is not None:
            claims.add(canonical)
    return claims


def _claims_supported(claims: set[str], source_claims: set[str]) -> bool:
    """True when every claimed number is in the source, allowing rounding.

    Models write a stored 49.59836 as "49.60" or "49.6". A claim with decimal
    places counts when a source number is within half a unit of its last
    place; a whole-number claim must appear exactly (so "50" is not accepted
    for 49.6, and no rounding to a round number slips in). With two or more
    decimal places, cutting the number short counts too (3.6386 -> 3.638).
    """
    sources = [Decimal(value) for value in source_claims]
    for claim in claims - source_claims:
        number = Decimal(claim)
        exponent = number.as_tuple().exponent
        if not isinstance(exponent, int) or exponent >= 0:
            return False
        half_unit = Decimal(5).scaleb(exponent - 1)
        if any(abs(source - number) <= half_unit for source in sources):
            continue
        unit = Decimal(1).scaleb(exponent)
        if exponent <= -2 and any(
            (source < 0) == (number < 0) and 0 <= abs(source) - abs(number) < unit
            for source in sources
        ):
            continue
        return False
    return True


# "Fell 3.25%" states the sign of a stored -3.2471 in words.
_DECLINE_RE = re.compile(
    r"(?<![a-z])(?:fell|falls?|falling|down|declin\w+|drop\w*|decreas\w+|lost|loss|negative|minus)(?![a-z])"
    r"|(?:انخفض|انخفاض|تراجع|هبط|هبوط|خسر|خسارة|سالب|سلبي)"
)
_WHOLE = r"(?<![\w.])[+-]?\d+(?![\w.,]*\d)"
# "Around 42", "scores of about 52 and 57", "≈ 90": openly rounded whole numbers.
_APPROXIMATE_RE = re.compile(
    r"(?:≈|~|∼|(?<![a-z])(?:about|around|approximately|roughly|approx\.?)(?![a-z])|(?<!\w)(?:حوالي|نحو|قرابة|يقارب))"
    rf"\s*(?P<numbers>{_WHOLE}%?(?:\s*(?:,|،|and|و)\s*{_WHOLE}%?)*)"
    rf"|(?P<before>{_WHOLE})%?\s+تقريبا(?!\w)"
)
_LIST_MARKER_RE = re.compile(r"\s*(?:[-*•]|\d{1,2}[.)])\s+")


def _unsupported_numbers(sentence: str, source_claims: set[str]) -> list[str]:
    """Numbers in one sentence that the source does not back up."""
    marker = _LIST_MARKER_RE.match(sentence)
    body = sentence[marker.end():] if marker else sentence
    normalized = _normalize_text(body).translate(_ARABIC_DIGIT_SEPARATORS).translate(_DASHES)
    sources = set(source_claims)
    if _DECLINE_RE.search(normalized):
        sources |= {value[1:] for value in source_claims if value.startswith("-")}
    rounded: set[str] = set()
    for match in _APPROXIMATE_RE.finditer(normalized):
        rounded |= _numeric_claims(match.group("numbers") or match.group("before"))
    half = Decimal("0.5")
    return sorted(
        claim
        for claim in _numeric_claims(body)
        if not _claims_supported({claim}, sources)
        and not (
            claim in rounded
            and any(abs(Decimal(source) - Decimal(claim)) <= half for source in sources)
        )
    )


@dataclass(frozen=True)
class SentenceIssue:
    """One number or word that makes one sentence of a draft unacceptable."""

    code: str  # "unsupported_numeric_claim" or "recommendation_language"
    token: str
    sentence: str
    recorded: str | None = None  # closest recorded number, when there is one

    def correction(self) -> str:
        quoted = f'"{self.token}" in: {self.sentence.strip()[:300]}'
        if self.code == "recommendation_language":
            return f"Remove or rephrase the action word {quoted}"
        if self.recorded is not None:
            return f"Write the recorded value {self.recorded} instead of {quoted}"
        return f"This number is not in the supplied data; remove {quoted}"


def _closest_recorded(claim: str, source_claims: set[str]) -> str | None:
    number = Decimal(claim)
    closest = min(
        (Decimal(value) for value in source_claims),
        key=lambda source: abs(source - number),
        default=None,
    )
    # Only a misquote of the same value (42 for 42.31). A looser match would tell
    # the model to swap a figure for an unrelated one ("$1 billion" for 0.6).
    if closest is None or abs(closest - number) > min(Decimal(1), abs(closest) * Decimal("0.025")):
        return None
    return format(round(closest, 2).normalize(), "f")


def _sentences(text: str) -> list[tuple[str, list[str]]]:
    """Split into lines of (list marker, sentences); joining them restores the text."""
    lines = []
    for line in text.splitlines(keepends=True):
        marker = _LIST_MARKER_RE.match(line)
        start = marker.end() if marker else 0
        parts = re.split(r"(?<=[.!?؟؛;])(?=\s)", line[start:])
        lines.append((line[:start], [part for part in parts if part]))
    return lines


def _sentence_issues(
    sentence: str, source_claims: set[str], allowed: RecommendationDecision | None
) -> list[SentenceIssue]:
    return [
        SentenceIssue(
            "unsupported_numeric_claim", number, sentence, _closest_recorded(number, source_claims)
        )
        for number in _unsupported_numbers(sentence, source_claims)
    ] + [
        SentenceIssue("recommendation_language", term, sentence)
        for term in find_advisory_language(sentence, allowed_decision=allowed)
    ]


def _fact_label_is_grounded(label: str, source_text: str) -> bool:
    normalized_label = _ISO_DATE_RE.sub(" ", _normalize_text(label))
    normalized_label = re.sub(
        r"\b(?:on|as|of|at|for|the|a|an|value|reading|indicator|قيمة|قراءة|المؤشر|مؤشر|المسجلة)\b",
        " ",
        normalized_label,
    )
    tokens = re.findall(r"[a-z][a-z0-9]*|[\u0621-\u064a]+", normalized_label)
    normalized_source = re.sub(
        r"[_\-]+", " ", _normalize_text(source_text)
    )
    if not tokens:
        return False
    if all(
        re.search(rf"(?<!\w){re.escape(token)}(?!\w)", normalized_source)
        for token in tokens
    ):
        return True
    # "RSI (14)" names the stored key RSI14: compare without spaces/punctuation.
    compact_label = re.sub(r"[\W_]+", "", normalized_label)
    return len(compact_label) >= 3 and compact_label in re.sub(r"[\W_]+", "", normalized_source)


def _serialize_tool_results(tool_results: Mapping[str, Sequence[Mapping[str, Any]]]) -> str:
    return json.dumps(tool_results, ensure_ascii=False, sort_keys=True, default=str)


def validate_stock_qa_draft(
    draft: StockQADraft,
    *,
    request: StockQARequest,
    tool_results: Mapping[str, Sequence[Mapping[str, Any]]],
) -> list[str]:
    """Return stable validation errors for unsupported or unsafe output."""
    errors: list[str] = []
    expected_disclaimer = (
        ARABIC_RISK_DISCLAIMER
        if request.language is ExplanationLanguage.ARABIC
        else ENGLISH_RISK_DISCLAIMER
    )
    if expected_disclaimer not in draft.disclaimer:
        errors.append("required_disclaimer_missing")

    risky_terms = find_recommendation_language(draft.answer)
    for fact in draft.facts:
        risky_terms.extend(find_recommendation_language(fact.label))
        risky_terms.extend(find_recommendation_language(fact.value))
    if risky_terms:
        errors.append("recommendation_language_detected")

    if any(fact.source_tool not in tool_results for fact in draft.facts):
        errors.append("fact_source_tool_not_used")

    requested_definitions = [
        str(result["definition"].get("name"))
        for result in tool_results.get("get_indicator_glossary", ())
        if isinstance(result.get("definition"), Mapping)
        and result["definition"].get("name")
    ]
    # Compare without spaces and punctuation: "RSI (14) value" names RSI14.
    def _compact(value: str) -> str:
        return re.sub(r"[\W_]+", "", _normalize_text(value))

    fact_labels = [_compact(fact.label) for fact in draft.facts]
    if any(
        not any(_compact(name) in label or (label and label in _compact(name)) for label in fact_labels)
        for name in requested_definitions
    ):
        errors.append("requested_glossary_definition_missing")

    asks_to_apply_indicators = re.search(
        r"\b(?:important|useful|relevant|here|for this stock)\b|مهم|مفيد|هنا|للسهم",
        request.question,
        re.IGNORECASE,
    )
    if asks_to_apply_indicators:
        market_tool_names = {
            name
            for name, results in tool_results.items()
            if name != "get_indicator_glossary"
            and any(result.get("payload") is not None for result in results)
        }
        if market_tool_names and not any(
            fact.source_tool in market_tool_names for fact in draft.facts
        ):
            errors.append("current_snapshot_facts_missing")

    requires_market_freshness = any(
        name != "get_indicator_glossary"
        and any(
            result.get("status") in {"available", "stale", "partial"}
            for result in results
        )
        for name, results in tool_results.items()
    )
    if requires_market_freshness:
        data_results = [
            result
            for name, results in tool_results.items()
            if name != "get_indicator_glossary"
            for result in results
        ]
        if not any(result.get("data_date") for result in data_results):
            errors.append("data_date_missing")
        if any(not result.get("freshness_status") for result in data_results):
            errors.append("freshness_missing")

    all_claims = _numeric_claims(draft.answer)
    for fact in draft.facts:
        all_claims.update(_numeric_claims(fact.label))
        all_claims.update(_numeric_claims(fact.value))
    evidence_claims = _source_numeric_claims(_serialize_tool_results(tool_results))
    if not _claims_supported(all_claims, evidence_claims):
        errors.append("unsupported_numeric_claim")

    for fact in draft.facts:
        sources = tool_results.get(fact.source_tool, ())
        source_text = _serialize_tool_results({fact.source_tool: sources})
        if not _fact_label_is_grounded(fact.label, source_text):
            errors.append("fact_label_not_grounded_in_source_tool")
        source_claims = _source_numeric_claims(source_text)
        value_text = _normalize_text(fact.value)
        value_grounded = value_text in _normalize_text(source_text)
        numeric_grounded = _claims_supported(_numeric_claims(fact.value), source_claims)
        if not value_grounded and not numeric_grounded:
            errors.append("fact_not_grounded_in_source_tool")
            break

    if len(draft.answer) > MAX_ANSWER_CHARS:
        errors.append("answer_too_long")
    return sorted(set(errors))


def validate_prepared_explanation_draft(
    draft: Any,
    *,
    mode: ExplanationMode,
    language: ExplanationLanguage,
    input_payload: Mapping[str, Any],
    evidence: EvidenceResult,
    expected_decision: RecommendationDecision | None = None,
) -> list[str]:
    """Validate prepared-mode citations, disclaimers, decision, and numbers."""
    errors: list[str] = []
    disclaimer = (
        ARABIC_RISK_DISCLAIMER
        if language is ExplanationLanguage.ARABIC
        else ENGLISH_RISK_DISCLAIMER
    )
    if disclaimer not in draft.disclaimer:
        errors.append("required_disclaimer_missing")

    if mode is ExplanationMode.RECOMMENDATION:
        if expected_decision is None or draft.decision != expected_decision:
            errors.append("recommendation_decision_changed")
    elif draft.decision is not None:
        errors.append("unexpected_decision_field")

    valid_citations = {item.evidence_id for item in evidence.items}
    if any(citation_id not in valid_citations for citation_id in draft.citation_ids):
        errors.append("fabricated_citation")

    errors.extend(
        issue.code
        for issue in find_prepared_draft_issues(
            draft,
            mode=mode,
            input_payload=input_payload,
            evidence=evidence,
            expected_decision=expected_decision,
        )
    )
    return sorted(set(errors))


def _grounding_rules(
    *,
    mode: ExplanationMode,
    input_payload: Mapping[str, Any],
    evidence: EvidenceResult,
    expected_decision: RecommendationDecision | None,
) -> tuple[set[str], RecommendationDecision | None]:
    """Numbers a draft may state, and the recorded decision it may name."""
    source_text = _serialize_tool_results(
        {
            "input": [input_payload],
            "evidence": [item.model_dump(mode="json") for item in evidence.items],
        }
    )
    # Only a recommendation explanation, or a follow-up about a recorded
    # recommendation, may name that recorded decision; alert answers and
    # other follow-ups must never tell the user what to do.
    allowed = expected_decision if mode is ExplanationMode.RECOMMENDATION else None
    if mode is ExplanationMode.FOLLOW_UP:
        subject = (input_payload.get("prior_context") or {}).get("authorized_subject") or {}
        if isinstance(subject, Mapping) and subject.get("subject_type") == "recommendation":
            try:
                allowed = RecommendationDecision(str(subject.get("decision")))
            except ValueError:
                allowed = None
    return _source_numeric_claims(source_text), allowed


def find_prepared_draft_issues(
    draft: Any,
    *,
    mode: ExplanationMode,
    input_payload: Mapping[str, Any],
    evidence: EvidenceResult,
    expected_decision: RecommendationDecision | None = None,
) -> list[SentenceIssue]:
    """Every unsupported number and disallowed action word, sentence by sentence."""
    source_claims, allowed = _grounding_rules(
        mode=mode, input_payload=input_payload, evidence=evidence, expected_decision=expected_decision
    )
    return [
        issue
        for text in (draft.summary, draft.explanation, *draft.facts, *draft.limitations)
        for _, sentences in _sentences(text)
        for sentence in sentences
        for issue in _sentence_issues(sentence, source_claims, allowed)
    ]


def remove_unsupported_sentences(
    draft: Any,
    *,
    mode: ExplanationMode,
    input_payload: Mapping[str, Any],
    evidence: EvidenceResult,
    expected_decision: RecommendationDecision | None = None,
) -> Any | None:
    """Drop only the sentences with an issue; None when too little is left.

    The caller must validate the result again before showing it.
    """
    source_claims, allowed = _grounding_rules(
        mode=mode, input_payload=input_payload, evidence=evidence, expected_decision=expected_decision
    )

    def clean(text: str) -> str:
        lines = []
        for marker, sentences in _sentences(text):
            kept = [s for s in sentences if not _sentence_issues(s, source_claims, allowed)]
            if sentences and not "".join(kept).strip():
                continue
            line = marker + "".join(kept)
            if len(kept) < len(sentences):
                line = marker + "".join(kept).lstrip()
                if line.count("**") % 2:
                    line = line.replace("**", "")
                line = line.rstrip() + ("\n" if sentences[-1].endswith("\n") else "")
            lines.append(line)
        return "".join(lines).strip()

    explanation = clean(draft.explanation)
    if len(explanation) < max(MIN_REPAIRED_CHARS, len(draft.explanation) * MIN_REPAIRED_SHARE):
        return None
    summary = clean(draft.summary)
    if not summary:
        first = next(part for _, parts in _sentences(explanation) for part in parts if part.strip())
        summary = first.strip()[:1000]
    return draft.model_copy(
        update={
            "summary": summary,
            "explanation": explanation,
            "facts": [text for fact in draft.facts if (text := clean(fact))],
            "limitations": [text for item in draft.limitations if (text := clean(item))],
        }
    )
