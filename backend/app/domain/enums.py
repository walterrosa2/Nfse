"""Enumerações de domínio. Valores persistidos como string (CHECK no banco)."""

from __future__ import annotations

from enum import StrEnum


class PreIssueStatus(StrEnum):
    RASCUNHO = "RASCUNHO"
    AGUARDANDO_REVISAO = "AGUARDANDO_REVISAO"
    VALIDADO = "VALIDADO"
    EMITINDO = "EMITINDO"
    EMITIDO = "EMITIDO"
    REJEITADO = "REJEITADO"
    CANCELADO = "CANCELADO"  # reservado para fase futura


class IssueStatus(StrEnum):
    """Estado técnico da tentativa de emissão (tabela nfse_issues)."""

    EMITINDO = "EMITINDO"
    EMITIDO = "EMITIDO"
    REJEITADO = "REJEITADO"
    # Envio pode ter sido processado pela SEFIN sem resposta (timeout/5xx): exige conciliação.
    PENDENTE_CONCILIACAO = "PENDENTE_CONCILIACAO"
    # Falha comprovadamente anterior ao processamento (conexão recusada, certificado, 4xx técnico).
    FALHA_TECNICA = "FALHA_TECNICA"


class PreIssueSource(StrEnum):
    RECORRENCIA = "RECORRENCIA"
    MANUAL = "MANUAL"


class RegistrationStatus(StrEnum):
    COMPLETO = "COMPLETO"
    INCOMPLETO = "INCOMPLETO"


class TaxIdType(StrEnum):
    CNPJ = "CNPJ"
    CPF = "CPF"


class Frequency(StrEnum):
    MENSAL = "MENSAL"
