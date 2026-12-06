"""Orquestração da emissão (ARCHITECTURE §8, T07.01–T07.05).

Fases por item:
  A0) garante número de DPS próprio (RN05), com checagem de conflito na SEFIN (GET /dps/{id});
  A)  transação com lock: valida estado/idempotência, monta XML, valida XSD, assina,
      persiste EMITINDO **antes** do envio (nunca há envio sem estado registrado);
  B)  envio ao provedor (fora de transação);
  C)  transação: aplica o resultado (EMITIDO / REJEITADO / FALHA_TECNICA / PENDENTE_CONCILIACAO).
Retry automático cego é proibido: incerteza (timeout/5xx/E0014) leva a PENDENTE_CONCILIACAO,
resolvido somente por `reconcile`, que consulta a SEFIN pelo Id da DPS.
Única exceção, determinística e segura: com NFSE_DPS_LAYOUT=auto, rejeição de ESQUEMA (E1235 citando finNFSe/xDescServ)
significa que a SEFIN espera o outro leiaute da DPS (NT 004 x NT 009). Erro de esquema é barrado antes de qualquer
processamento (não gera NFS-e), então a MESMA DPS (mesmo nDPS) é reenviada UMA vez no outro leiaute.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from loguru import logger
from lxml import etree
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import Settings, get_settings, set_runtime_dps_layout
from app.core.exceptions import AppError, DomainError, IdempotencyError, NotFoundError
from app.core.logging import correlation_id_var
from app.domain.enums import IssueStatus
from app.domain.enums import PreIssueStatus as S
from app.domain.idempotency import build_dps_id
from app.domain.rules import ensure_transition, format_amount, only_digits
from app.integrations.sefin import get_provider
from app.integrations.sefin.adapter import IssueResult, NfseProvider, NfseResult
from app.integrations.sefin.errors import ProviderError
from app.models import DpsSequence, IssuerCompany, NfseIssue, PreIssue, User
from app.services import dps_factory
from app.services.certificate_service import CertificateError, certificate_configured, load_certificate
from app.services.dps_xml_service import NFSE_NS, DpsData, build_dps_xml
from app.services.storage_service import XmlStorage
from app.services.xml_signer import sign_xml
from app.services.xsd_validation_service import dps_schema_path, validate_xml

DUPLICATE_DPS_CODES = {"E0014"}
SCHEMA_FAILURE_CODE = "E1235"  # "Falha no esquema XML do DF-e"
_LAYOUT_HINTS = ("finnfse", "xdescserv", "inddest")  # elementos exigidos/movidos pela NT 009 (releases 1 e 2)
LOCAL_CONFLICT_CODE = "LOCAL_CONFLITO_DPS"
_PARSER = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False)


@dataclass
class ItemResult:
    pre_issue_id: int
    ok: bool
    status: str
    message: str
    access_key: str | None = None
    nfse_number: str | None = None
    errors: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class IssueService:
    def __init__(
        self,
        db: Session,
        provider: NfseProvider | None = None,
        settings: Settings | None = None,
        storage: XmlStorage | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self._provider_override = provider
        self.storage = storage or XmlStorage(self.settings.xml_storage_dir)

    # ------------------------------------------------------------------ util
    @property
    def cid(self) -> str:
        return correlation_id_var.get()

    @property
    def provider(self) -> NfseProvider:
        """Provedor padrão (compatibilidade). A emissão usa `_provider_for(issuer)`, com o certificado do emitente."""
        return self._provider_override or get_provider()

    def _provider_for(self, issuer: IssuerCompany) -> NfseProvider:
        return self._provider_override or get_provider(issuer)

    def _ensure_same_issuer(self, ids: list[int], issuer: IssuerCompany | None) -> None:
        """CA15: o lote inteiro é recusado, antes de alocar número ou enviar, se misturar emitentes."""
        owners = dict(self.db.execute(select(PreIssue.id, PreIssue.issuer_id).where(PreIssue.id.in_(ids))).all())
        if issuer is not None:
            foreign = sorted(i for i, owner in owners.items() if owner != issuer.id)
            if foreign:
                raise DomainError(
                    f"Lote recusado: pré-emissão(ões) {foreign} não pertencem ao emitente selecionado. "
                    "Nada foi enviado."
                )
        elif len(set(owners.values())) > 1:
            raise DomainError("Lote recusado: as pré-emissões pertencem a emitentes diferentes. Nada foi enviado.")

    def _lock_pre_issue(self, pre_issue_id: int) -> PreIssue:
        # Lock pessimista da linha (PostgreSQL); em SQLite a escrita já é serializada.
        self.db.execute(select(PreIssue.id).where(PreIssue.id == pre_issue_id).with_for_update())
        pi = self.db.get(PreIssue, pre_issue_id, populate_existing=True)
        if pi is None:
            raise NotFoundError("Pré-emissão não encontrada.")
        return pi

    def _next_number(self, issuer_id: int, series: str) -> int:
        """Próximo nº de DPS do (emitente, série), com a linha da sequência travada (FOR UPDATE).

        Se a linha ainda não existe (1ª emissão da série), ela é criada com INSERT protegido por SAVEPOINT:
        duas emissões simultâneas não disputam a criação (a perdedora relê a linha criada e a trava).
        """
        where = (DpsSequence.issuer_id == issuer_id, DpsSequence.series == series)
        if self.db.execute(select(DpsSequence.next_number).where(*where).with_for_update()).first() is None:
            try:
                with self.db.begin_nested():
                    self.db.add(DpsSequence(issuer_id=issuer_id, series=series, next_number=1))
                    self.db.flush()
            except IntegrityError:
                pass  # outra transação criou a linha primeiro
            self.db.execute(select(DpsSequence.next_number).where(*where).with_for_update())
        seq = self.db.get(DpsSequence, (issuer_id, series), populate_existing=True)
        number = seq.next_number
        seq.next_number = number + 1
        return number

    # ------------------------------------------------------------------ A0
    def _ensure_dps_number(self, pi: PreIssue) -> NfseIssue:
        """Reutiliza o número da tentativa anterior (rejeição/falha técnica não geram NFS-e);
        aloca novo número apenas na primeira tentativa ou após conflito de numeração."""
        issuer = self.db.get(IssuerCompany, pi.issuer_id)
        if issuer is None:
            raise DomainError("Empresa emitente não cadastrada.")
        issue = pi.issue
        if issue is not None and issue.rejection_code != LOCAL_CONFLICT_CODE:
            return issue
        for _ in range(20):
            number = self._next_number(issuer.id, issuer.dps_series)
            dps_id = build_dps_id(issuer.ibge_code, issuer.cnpj, issuer.dps_series, number)
            self.db.commit()  # número consumido mesmo se não usado (sequência monotônica)
            # RN05: verifica na SEFIN se o Id já gerou NFS-e (numeração usada fora deste sistema).
            try:
                existing = self._provider_for(issuer).find_access_key_by_dps(dps_id, correlation_id=self.cid)
            except ProviderError as exc:
                raise AppError(f"Não foi possível verificar a numeração da DPS na SEFIN: {exc.message}") from None
            if existing:
                logger.warning("DPS {dps} já utilizada na SEFIN; avançando numeração.", dps=dps_id)
                audit.record(
                    self.db,
                    action="dps.number_conflict",
                    result="skipped",
                    entity_type="dps",
                    entity_id=dps_id,
                    issuer_id=issuer.id,
                )
                self.db.commit()
                continue
            if issue is None:
                issue = NfseIssue(
                    issuer_id=issuer.id,
                    pre_issue_id=pi.id,
                    dps_series=issuer.dps_series,
                    dps_number=number,
                    dps_id=dps_id,
                    environment=self.settings.nfse_env,
                    status=IssueStatus.FALHA_TECNICA,
                    attempts=0,
                    rejection_details_json=[],
                )
                self.db.add(issue)
            else:
                issue.dps_series, issue.dps_number, issue.dps_id = issuer.dps_series, number, dps_id
                issue.rejection_code = None
            try:
                self.db.commit()
            except IntegrityError:
                self.db.rollback()
                raise DomainError("Emissão concorrente detectada para esta pré-emissão.") from None
            self.db.refresh(pi)
            return issue
        raise AppError("Não foi possível obter número de DPS livre após 20 tentativas.")

    # ------------------------------------------------------------------ API
    def issue_many(
        self, pre_issue_ids: list[int], user: User | None, issuer: IssuerCompany | None = None
    ) -> list[ItemResult]:
        """T07.04: processa individualmente; erro em uma nota não aborta as demais.

        Com `issuer`, todas as pré-emissões precisam ser dele; sem, precisam ser de um único emitente.
        """
        results: list[ItemResult] = []
        ordered = list(dict.fromkeys(pre_issue_ids))  # remove duplicados preservando ordem
        self._ensure_same_issuer(ordered, issuer)
        for pid in ordered:
            try:
                results.append(self.issue_one(pid, user))
            except AppError as exc:
                self.db.rollback()
                results.append(ItemResult(pid, False, "ERRO", exc.message))
            except Exception:  # noqa: BLE001 - nunca derrubar o lote
                self.db.rollback()
                logger.exception("Erro inesperado na emissão da pré-emissão {id}", id=pid)
                results.append(ItemResult(pid, False, "ERRO", "Erro interno inesperado; verifique os logs."))
        return results

    def issue_one(self, pre_issue_id: int, user: User | None) -> ItemResult:
        pi = self.db.get(PreIssue, pre_issue_id)
        if pi is None:
            raise NotFoundError("Pré-emissão não encontrada.")
        self._guard_idempotency(pi)
        if pi.status != S.VALIDADO:
            raise DomainError(f"Somente pré-emissões VALIDADAS podem ser emitidas (atual: {pi.status.value}).")

        self._ensure_dps_number(pi)

        # ---------------- Fase A
        pi = self._lock_pre_issue(pre_issue_id)
        self._guard_idempotency(pi)
        if pi.status != S.VALIDADO:
            self.db.rollback()
            raise DomainError(f"Estado alterado concorrentemente para {pi.status.value}.")
        issue = pi.issue
        issuer = self.db.get(IssuerCompany, pi.issuer_id)
        provider = self._provider_for(issuer)
        errors = dps_factory.business_errors(pi, issuer)
        if errors:
            return self._back_to_review(pi, errors, user)

        data = dps_factory.build_dps_data(
            pi,
            issuer,
            self.settings,
            series=issue.dps_series,
            number=issue.dps_number,
            dh_emi=dps_factory.emission_datetime(),
        )
        if data.dps_id != issue.dps_id:
            raise DomainError(
                "Os dados do emitente mudaram depois que o número da DPS foi reservado; revise o cadastro da empresa."
            )
        xml = build_dps_xml(data)
        xsd_errors = validate_xml(xml)
        if xsd_errors:  # CA03: bloqueia envio
            return self._back_to_review(
                pi, [{"field": "xsd", "message": e.message, "path": e.path} for e in xsd_errors], user
            )
        try:
            xml = self._sign(xml, issuer)
        except CertificateError as exc:
            issue.status = IssueStatus.FALHA_TECNICA
            issue.last_error = f"CERTIFICADO: {exc}"
            audit.record(
                self.db,
                action="issue.certificate_error",
                result="failure",
                user=user,
                entity_type="pre_issue",
                entity_id=pi.id,
                issuer_id=pi.issuer_id,
            )
            self.db.commit()
            return ItemResult(pi.id, False, pi.status.value, f"Falha no certificado: {exc}")

        issue.dps_xml_storage_ref = self.storage.save("dps", pi.competence_month, issue.dps_id, xml)
        issue.status = IssueStatus.EMITINDO
        issue.attempts += 1
        issue.last_error = None
        issue.external_request_id = self.cid
        issue.environment = self.settings.nfse_env
        issue.xsd_version = self.settings.xsd_tag
        pi.status = ensure_transition(pi.status, S.EMITINDO)
        audit.record(
            self.db,
            action="issue.send",
            result="started",
            user=user,
            entity_type="pre_issue",
            entity_id=pi.id,
            issuer_id=pi.issuer_id,
            metadata={
                "dps_id": issue.dps_id,
                "attempt": issue.attempts,
                "provider": provider.name,
                "env": self.settings.nfse_env,
            },
        )
        self.db.commit()

        # ---------------- Fase B
        try:
            result = provider.issue(xml, correlation_id=self.cid)
        except ProviderError as exc:
            return self._handle_provider_error(pi.id, exc, user)

        # A SEFIN espera o outro leiaute da DPS? Reenvia a MESMA DPS (mesmo nDPS) uma vez no outro leiaute.
        if self._is_layout_mismatch(result):
            return self._retry_other_layout(pi.id, data, issuer, provider, xml, result, user)

        # ---------------- Fase C
        return self._apply_result(pi.id, result, user)

    def reconcile(self, pre_issue_id: int, user: User | None) -> ItemResult:
        """T07.05: consulta a SEFIN pelo Id da DPS antes de qualquer novo envio."""
        pi = self.db.get(PreIssue, pre_issue_id)
        if pi is None:
            raise NotFoundError("Pré-emissão não encontrada.")
        issue = pi.issue
        if issue is None or issue.status not in (IssueStatus.PENDENTE_CONCILIACAO, IssueStatus.EMITINDO):
            raise DomainError("Não há emissão pendente de conciliação para esta pré-emissão.")
        provider = self._provider_for(self.db.get(IssuerCompany, pi.issuer_id))
        try:
            key = provider.find_access_key_by_dps(issue.dps_id, correlation_id=self.cid)
            nfse = provider.get_by_access_key(key, correlation_id=self.cid) if key else None
        except ProviderError as exc:
            pi = self._lock_pre_issue(pre_issue_id)
            pi.issue.last_error = f"Conciliação falhou ({exc.kind}): {exc.message}"
            audit.record(
                self.db,
                action="issue.reconcile",
                result="failure",
                user=user,
                entity_type="pre_issue",
                entity_id=pi.id,
                issuer_id=pi.issuer_id,
                metadata={"kind": exc.kind},
            )
            self.db.commit()
            return ItemResult(pi.id, False, pi.status.value, pi.issue.last_error)

        pi = self._lock_pre_issue(pre_issue_id)
        issue = pi.issue
        if nfse is None:
            # Comprovado que a DPS não gerou NFS-e: liberar novo envio com o MESMO número.
            issue.status = IssueStatus.FALHA_TECNICA
            issue.last_error = "Conciliação: DPS não localizada na SEFIN; reenvio liberado."
            if pi.status == S.EMITINDO:
                pi.status = ensure_transition(pi.status, S.VALIDADO)
            audit.record(
                self.db,
                action="issue.reconcile",
                result="not_found",
                user=user,
                entity_type="pre_issue",
                entity_id=pi.id,
                issuer_id=pi.issuer_id,
                metadata={"dps_id": issue.dps_id},
            )
            self.db.commit()
            return ItemResult(pi.id, True, pi.status.value, issue.last_error)

        if not self._nfse_matches(nfse, pi, issue):
            issue.status = IssueStatus.REJEITADO
            issue.rejection_code = LOCAL_CONFLICT_CODE
            issue.rejection_message = (
                "A NFS-e encontrada para este número de DPS não corresponde a esta "
                "pré-emissão. Um novo número será alocado no próximo envio."
            )
            if pi.status == S.EMITINDO:
                pi.status = ensure_transition(pi.status, S.REJEITADO)
            audit.record(
                self.db,
                action="issue.reconcile",
                result="conflict",
                user=user,
                entity_type="pre_issue",
                entity_id=pi.id,
                issuer_id=pi.issuer_id,
                metadata={"dps_id": issue.dps_id},
            )
            self.db.commit()
            return ItemResult(pi.id, False, pi.status.value, issue.rejection_message)

        res = IssueResult(
            success=True,
            access_key=nfse.access_key,
            nfse_xml=nfse.nfse_xml,
            nfse_number=nfse.nfse_number,
            processed_at=nfse.processed_at,
        )
        self.db.commit()
        out = self._apply_result(pi.id, res, user, action="issue.reconcile")
        out.message = "Conciliação: NFS-e localizada e registrada."
        return out

    # ------------------------------------------------------------------ leiaute adaptativo (NFSE_DPS_LAYOUT=auto)
    def _is_layout_mismatch(self, result: IssueResult) -> bool:
        """E1235 (falha de esquema) citando finNFSe/xDescServ = a SEFIN espera o outro leiaute da DPS."""
        if result.success or not self.settings.dps_layout_adaptive:
            return False
        for r in result.rejections:
            if r.code == SCHEMA_FAILURE_CODE:
                text = f"{r.description} {r.complement or ''}".lower()
                # Só erro de ESTRUTURA (elemento filho inválido / conteúdo incompleto). Erro de VALOR de um campo,
                # como "Element 'xDescServ': [facet 'maxLength'] ...", também cita o campo, mas a troca não resolve.
                structural = "invalid child element" in text or "incomplete content" in text
                if structural and any(hint in text for hint in _LAYOUT_HINTS):
                    return True
        return False

    def _retry_other_layout(
        self,
        pre_issue_id: int,
        data: DpsData,
        issuer: IssuerCompany,
        provider: NfseProvider,
        rejected_xml: bytes,
        first: IssueResult,
        user: User | None,
    ) -> ItemResult:
        current = data.layout
        other = "nt004" if current == "nt009" else "nt009"
        # A resposta que motivou a troca fica registrada (a rejeição final visível é a da 2ª tentativa).
        first_detail = " | ".join(f"{r.code}: {r.description} {r.complement or ''}".strip() for r in first.rejections)[
            :500
        ]
        pi = self._lock_pre_issue(pre_issue_id)
        issue = pi.issue
        try:
            xml = build_dps_xml(replace(data, layout=other))
            xsd_errors = validate_xml(xml, dps_schema_path(other))
            if xsd_errors:
                raise ValueError(xsd_errors[0].message)
            xml = self._sign(xml, issuer)
        except (ValueError, CertificateError) as exc:
            # Não foi possível montar a DPS do outro leiaute: mantém a rejeição original, sem reenvio.
            logger.error("Retentativa em {to} abortada para {dps}: {err}", to=other, dps=issue.dps_id, err=exc)
            return self._apply_result(pre_issue_id, first, user)

        # Guarda os bytes exatamente como foram rejeitados (evidência) e substitui a DPS corrente pela reenviada.
        self.storage.save("dps", pi.competence_month, f"{issue.dps_id}-{current}-rejeitada", rejected_xml)
        issue.dps_xml_storage_ref = self.storage.save("dps", pi.competence_month, issue.dps_id, xml)
        issue.attempts += 1
        issue.xsd_version = self.settings.xsd_tag_for(other)
        issue.external_request_id = self.cid
        audit.record(
            self.db,
            action="issue.layout_retry",
            result="started",
            user=user,
            entity_type="pre_issue",
            entity_id=pi.id,
            issuer_id=pi.issuer_id,
            metadata={
                "dps_id": issue.dps_id,
                "from": current,
                "to": other,
                "attempt": issue.attempts,
                "first_rejection": first_detail,
            },
        )
        self.db.commit()
        logger.warning(
            "SEFIN rejeitou a DPS {dps} por esquema (E1235); reenviando a mesma DPS no leiaute {to}. Resp.: {detail}",
            dps=issue.dps_id,
            to=other,
            detail=first_detail,
        )

        try:
            result = provider.issue(xml, correlation_id=self.cid)
        except ProviderError as exc:
            return self._handle_provider_error(pre_issue_id, exc, user)
        if result.success:
            set_runtime_dps_layout(other)  # os próximos envios já saem no leiaute que a SEFIN aceitou
            logger.warning("Leiaute da DPS ajustado automaticamente para {to}.", to=other)
        return self._apply_result(pre_issue_id, result, user)

    # ------------------------------------------------------------------ internos
    def _guard_idempotency(self, pi: PreIssue) -> None:
        if pi.status == S.EMITIDO or (pi.issue is not None and pi.issue.status == IssueStatus.EMITIDO):
            raise IdempotencyError("Esta pré-emissão já foi emitida (RN02).")
        if pi.issue is not None and pi.issue.status in (IssueStatus.PENDENTE_CONCILIACAO, IssueStatus.EMITINDO):
            raise IdempotencyError("Há envio anterior com resultado incerto: execute a conciliação antes.")
        if pi.recurrence_id is not None:
            dup = self.db.scalars(
                select(PreIssue).where(
                    PreIssue.recurrence_id == pi.recurrence_id,
                    PreIssue.competence_month == pi.competence_month,
                    PreIssue.id != pi.id,
                )
            ).first()
            if dup is not None:  # defesa adicional à UNIQUE (RN04)
                raise IdempotencyError("Já existe pré-emissão desta recorrência nesta competência.")

    def _sign(self, xml: bytes, issuer: IssuerCompany) -> bytes:
        configured = certificate_configured(issuer, self.settings)
        if self._provider_for(issuer).name == "mock" and not configured:
            return xml  # ambiente de simulação sem certificado
        cert = load_certificate(self.settings, issuer)
        return sign_xml(xml, cert.private_key, cert.certificate, algorithm=self.settings.nfse_signature_algorithm)

    def _back_to_review(self, pi: PreIssue, errors: list[dict], user: User | None) -> ItemResult:
        pi.validation_errors_json = errors
        pi.status = ensure_transition(pi.status, S.AGUARDANDO_REVISAO)
        audit.record(
            self.db,
            action="issue.blocked_validation",
            result="failure",
            user=user,
            entity_type="pre_issue",
            entity_id=pi.id,
            issuer_id=pi.issuer_id,
            metadata={"errors": len(errors)},
        )
        self.db.commit()
        return ItemResult(pi.id, False, pi.status.value, "Validação falhou; envio bloqueado.", errors=errors)

    def _handle_provider_error(self, pre_issue_id: int, exc: ProviderError, user: User | None) -> ItemResult:
        pi = self._lock_pre_issue(pre_issue_id)
        issue = pi.issue
        issue.last_error = f"{exc.kind}: {exc.message}"
        if exc.processing_uncertain:
            issue.status = IssueStatus.PENDENTE_CONCILIACAO  # pré-emissão permanece EMITINDO
            msg = "Resultado incerto (" + exc.kind + "). Execute a conciliação antes de reenviar."
            outcome = "uncertain"
        else:
            issue.status = IssueStatus.FALHA_TECNICA
            pi.status = ensure_transition(pi.status, S.VALIDADO)
            msg = f"Falha técnica sem processamento ({exc.kind}): {exc.message}. Pode reenviar."
            outcome = "technical_failure"
        audit.record(
            self.db,
            action="issue.send",
            result=outcome,
            user=user,
            entity_type="pre_issue",
            entity_id=pi.id,
            issuer_id=pi.issuer_id,
            metadata={"kind": exc.kind, "http_status": exc.status_code},
        )
        self.db.commit()
        return ItemResult(pi.id, False, pi.status.value, msg)

    def _apply_result(
        self, pre_issue_id: int, result: IssueResult, user: User | None, action: str = "issue.send"
    ) -> ItemResult:
        pi = self._lock_pre_issue(pre_issue_id)
        issue = pi.issue
        if result.success:
            if result.nfse_xml:
                issue.nfse_xml_storage_ref = self.storage.save(
                    "nfse", pi.competence_month, f"NFS{result.access_key}", result.nfse_xml
                )
            issue.status = IssueStatus.EMITIDO
            issue.access_key = result.access_key
            issue.nfse_number = result.nfse_number
            issue.issued_at = result.processed_at or dps_factory.now_brt()
            issue.rejection_code = issue.rejection_message = None
            issue.rejection_details_json = [a.as_dict() for a in result.alerts]
            pi.status = ensure_transition(pi.status, S.EMITIDO)
            pi.validation_errors_json = []
            audit.record(
                self.db,
                action=action,
                result="success",
                user=user,
                entity_type="pre_issue",
                entity_id=pi.id,
                issuer_id=pi.issuer_id,
                metadata={"access_key": result.access_key, "nfse_number": result.nfse_number},
            )
            self.db.commit()
            return ItemResult(pi.id, True, pi.status.value, "NFS-e emitida.", result.access_key, result.nfse_number)

        codes = {r.code for r in result.rejections}
        if codes & DUPLICATE_DPS_CODES:
            issue.status = IssueStatus.PENDENTE_CONCILIACAO
            issue.last_error = "SEFIN informa DPS já processada (E0014). Execute a conciliação."
            issue.rejection_details_json = [r.as_dict() for r in result.rejections]
            audit.record(
                self.db,
                action=action,
                result="duplicate",
                user=user,
                entity_type="pre_issue",
                entity_id=pi.id,
                issuer_id=pi.issuer_id,
                metadata={"codes": sorted(codes)},
            )
            self.db.commit()
            return ItemResult(pi.id, False, pi.status.value, issue.last_error)

        first = result.rejections[0] if result.rejections else None
        issue.status = IssueStatus.REJEITADO
        issue.rejection_code = first.code if first else "SEM_CODIGO"
        issue.rejection_message = "; ".join(f"{r.code} - {r.description}" for r in result.rejections)[:4000]
        issue.rejection_details_json = [r.as_dict() for r in result.rejections]
        pi.status = ensure_transition(pi.status, S.REJEITADO)
        audit.record(
            self.db,
            action=action,
            result="rejected",
            user=user,
            entity_type="pre_issue",
            entity_id=pi.id,
            issuer_id=pi.issuer_id,
            metadata={"codes": sorted(codes)},
        )
        self.db.commit()
        return ItemResult(pi.id, False, pi.status.value, "Rejeitada pela SEFIN.", errors=issue.rejection_details_json)

    def _nfse_matches(self, nfse: NfseResult, pi: PreIssue, issue: NfseIssue) -> bool:
        """Confere se a NFS-e localizada pertence a esta pré-emissão (Id DPS, tomador e valor)."""
        try:
            root = etree.fromstring(nfse.nfse_xml, _PARSER)
        except etree.XMLSyntaxError:
            return False
        inf = root.find(f".//{{{NFSE_NS}}}infDPS")
        if inf is None or inf.get("Id") != issue.dps_id:
            return False
        toma = inf.find(f"{{{NFSE_NS}}}toma")
        doc = (toma.findtext(f"{{{NFSE_NS}}}CNPJ") or toma.findtext(f"{{{NFSE_NS}}}CPF")) if toma is not None else None
        v = inf.findtext(f".//{{{NFSE_NS}}}vServ")
        return only_digits(doc) == only_digits(pi.client.tax_id) and v == format_amount(pi.amount)
