"""External Vietnamese banking taxonomy, recurring memo fingerprinting, and PII redaction."""

import re
import unicodedata
from functools import lru_cache
from os import environ
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.planner import CashflowCategory


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    return " ".join(
        re.sub(
            r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))
        ).split()
    )


class ClassificationRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: CashflowCategory
    pattern: str = Field(min_length=1)


class CashflowTaxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1)
    noise_patterns: list[str] = Field(default_factory=list)
    payment_verbs: list[str] = Field(default_factory=list)
    vietnamese_surnames: list[str] = Field(default_factory=list)
    merchant_context_guards: list[str] = Field(default_factory=list)
    protected_non_name_phrases: list[str] = Field(default_factory=list)
    protected_follow_tokens: list[str] = Field(default_factory=list)
    inflow_rules: list[ClassificationRule] = Field(default_factory=list)
    outflow_rules: list[ClassificationRule] = Field(default_factory=list)
    one_off_keywords: list[str] = Field(default_factory=list)


@lru_cache(maxsize=4)
def load_cashflow_taxonomy(path: str | Path | None = None) -> CashflowTaxonomy:
    if path is None:
        default_path = Path(__file__).resolve().parents[3] / "data" / "cashflow_taxonomy.yaml"
        path = environ.get("CASHFLOW_TAXONOMY_PATH") or default_path
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return CashflowTaxonomy.model_validate(raw)


@lru_cache(maxsize=4)
def _compiled_patterns(version: str):
    tax = load_cashflow_taxonomy()
    noise_res = tuple(re.compile(p) for p in tax.noise_patterns)
    verb_res = tuple(
        re.compile(rf"\b{re.escape(v)}\b")
        for v in sorted(tax.payment_verbs, key=len, reverse=True)
    )
    inflow_res = tuple((rule.category, re.compile(rule.pattern)) for rule in tax.inflow_rules)
    outflow_res = tuple((rule.category, re.compile(rule.pattern)) for rule in tax.outflow_rules)
    one_off_re = re.compile(
        r"\b(?:" + "|".join(re.escape(kw) for kw in sorted(tax.one_off_keywords, key=len, reverse=True)) + r")\b"
    )
    return {
        "noise_res": noise_res,
        "verb_res": verb_res,
        "inflow_res": inflow_res,
        "outflow_res": outflow_res,
        "one_off_re": one_off_re,
        "surnames": frozenset(tax.vietnamese_surnames),
        "guards": tuple(tax.merchant_context_guards),
        "protected_phrases": tuple(tax.protected_non_name_phrases),
        "protected_follow": frozenset(tax.protected_follow_tokens),
    }


def compiled_taxonomy():
    tax = load_cashflow_taxonomy()
    return _compiled_patterns(tax.version)


def _strip_noise(text: str) -> str:
    compiled = compiled_taxonomy()
    cleaned = text
    for pattern in compiled["noise_res"]:
        cleaned = pattern.sub(" ", cleaned)
    return " ".join(cleaned.split())


def recurring_signature(memo: str) -> str:
    """Return a bank-noise-free normalized memo signature for recurring stream matching."""
    cleaned = _strip_noise(normalize(memo))
    alpha_count = sum(1 for ch in cleaned if "a" <= ch <= "z")
    return cleaned if alpha_count >= 2 else ""


def _strip_person_names(tokens: list[str]) -> list[str]:
    compiled = compiled_taxonomy()
    surnames: frozenset[str] = compiled["surnames"]
    guards: tuple[str, ...] = compiled["guards"]
    protected_phrases: tuple[str, ...] = compiled["protected_phrases"]
    protected_follow: frozenset[str] = compiled["protected_follow"]

    result: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in surnames and i + 1 < len(tokens):
            tail_context = " ".join(result[-2:])
            single_context = result[-1] if result else ""
            if any(
                tail_context == g or tail_context.endswith(" " + g) or single_context == g
                for g in guards
            ):
                result.append(tok)
                i += 1
                continue

            # Check if starting at i or ending at i matches a protected non-name phrase (e.g., "ha noi", "dich vu")
            prev_2 = f"{result[-1]} {tok}" if result else ""
            ahead_2 = f"{tok} {tokens[i + 1]}"
            ahead_3 = f"{tok} {tokens[i + 1]} {tokens[i + 2]}" if i + 2 < len(tokens) else ""
            if any(prev_2 == p or ahead_2 == p or ahead_3 == p for p in protected_phrases):
                result.append(tok)
                i += 1
                continue

            # Collect 1..3 following purely alphabetic short tokens (typical Vietnamese middle + given name)
            span_end = i + 1
            while (
                span_end < len(tokens)
                and span_end - i <= 3
                and tokens[span_end].isalpha()
                and 1 <= len(tokens[span_end]) <= 7
                and tokens[span_end] not in protected_follow
                and tokens[span_end] not in {"q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8", "q9", "q10"}
            ):
                span_end += 1

            # Require 2..4 tokens total (surname + 1..3 given/middle tokens) to strip as a person name
            if span_end - i >= 2:
                i = span_end
                continue

        result.append(tok)
        i += 1
    return result


def redact_memo_for_ai(memo: str) -> str:
    """Strip bank references, payment verbs, account numbers, and personal names before AI classification."""
    if not memo or not memo.strip():
        return ""
    compiled = compiled_taxonomy()
    cleaned = _strip_noise(normalize(memo[:240]))
    if not cleaned:
        return ""
    for verb_re in compiled["verb_res"]:
        cleaned = verb_re.sub(" ", cleaned)
    tokens = _strip_person_names(cleaned.split())
    final = " ".join(tokens).strip()
    if len(final) < 3 or not any("a" <= ch <= "z" for ch in final):
        return ""
    return final
