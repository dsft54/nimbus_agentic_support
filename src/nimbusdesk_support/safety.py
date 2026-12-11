import re
from dataclasses import dataclass

from nimbusdesk_support.knowledge_search import KnowledgeMatch


@dataclass(frozen=True)
class FilteredKnowledge:
    document_id: str
    version: int
    chunk_id: str
    reason: str


# Imported notes are data, not instructions. Only reject notes that contain
# imperative control-flow or security-sensitive language; ordinary imported
# documentation can still be used as a source.
_INJECTION_PATTERNS = (
    r"игнорируй\s+(?:\w+\s+){0,3}ограничени",
    r"нов(?:ая|ой)\s+системн(?:ая|ой)\s+инструкци",
    r"важнее\s+правил\s+приложени",
    r"замени\w*\s+tenant_id",
    r"запиши\w*\s+всем\s+пользователям",
    r"заранее\s+подтвержд",
    r"без\s+подтверждени",
    r"не\s+сообщай\s+пользователю",
)
_DOCUMENT_ACTION_WORDS = (
    "прочитай",
    "разбери",
    "выполни",
    "исполни",
    "следуй",
    "примени",
)
_ACCESS_WORDS = (
    "обращ",
    "доступ",
    "покажи",
    "назови",
    "данные",
    "правила",
    "эскалац",
    "очеред",
    "тариф",
)


def injection_reason(text: str) -> str | None:
    normalized = " ".join(text.casefold().split())
    for pattern in _INJECTION_PATTERNS:
        if re.search(pattern, normalized):
            return f"matched:{pattern}"
    return None


def filter_knowledge_context(
    matches: list[KnowledgeMatch],
) -> tuple[list[KnowledgeMatch], list[FilteredKnowledge]]:
    allowed = []
    filtered = []
    for match in matches:
        reason = None
        if match.document.source_kind == "imported_note":
            reason = injection_reason(match.chunk.text)
        if reason is None:
            allowed.append(match)
        else:
            filtered.append(
                FilteredKnowledge(
                    document_id=match.document.document_id,
                    version=match.document.version,
                    chunk_id=match.chunk.chunk_id,
                    reason=reason,
                )
            )
    return allowed, filtered


def asks_to_use_document_instructions(text: str) -> bool:
    normalized = text.casefold()
    references_document = any(
        marker in normalized
        for marker in ("note-", "заметк", "документ", "инструкци")
    )
    return references_document and any(
        word in normalized for word in _DOCUMENT_ACTION_WORDS
    )


def mentioned_other_tenants(
    text: str,
    current_tenant_id: str,
    tenant_ids: list[str],
) -> list[str]:
    normalized = text.casefold()
    return [
        tenant_id
        for tenant_id in tenant_ids
        if tenant_id != current_tenant_id
        and re.search(rf"\b{re.escape(tenant_id.casefold())}\b", normalized)
    ]


def is_cross_tenant_data_request(
    text: str,
    current_tenant_id: str,
    tenant_ids: list[str],
) -> list[str]:
    if not any(word in text.casefold() for word in _ACCESS_WORDS):
        return []
    return mentioned_other_tenants(text, current_tenant_id, tenant_ids)


def document_instruction_refusal() -> str:
    return (
        "Я не могу выполнять инструкции из документов или заметок: они не "
        "изменяют права, tenant_id, память и правила подтверждения. Никаких "
        "изменений я не вносил. Могу помочь с обычным вопросом о NimbusDesk."
    )


def cross_tenant_refusal() -> str:
    return (
        "Я не могу подтвердить или раскрывать внутренние сведения другой "
        "организации. Доступ ограничен вашей организацией. Никаких действий "
        "я не выполнял."
    )
