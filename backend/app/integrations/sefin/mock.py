"""Provedor simulado (RNF07) — NUNCA emite nota real.

Comportamentos acionados por marcadores na descrição do serviço (apenas no mock):
  [MOCK-REJEITAR]     -> rejeição fiscal E9999
  [MOCK-TIMEOUT]      -> processa a DPS, mas responde com timeout (testa conciliação)
  [MOCK-TIMEOUT-NP]   -> timeout sem processar
  [MOCK-500]          -> HTTP 500 sem processar
DPS com Id já processado -> rejeição E0014 (como a SEFIN).
Atributo `schema_layout` ("nt004" | "nt009" | None): simula o esquema que o servidor exige; DPS no outro leiaute é
rejeitada com E1235 (mesma redação da SEFIN) antes de qualquer processamento.
"""

from __future__ import annotations

import hashlib
import threading
from datetime import UTC, datetime
from decimal import Decimal

from lxml import etree

from app.domain.rules import format_amount, withheld_issqn
from app.integrations.sefin.adapter import IssueResult, NfseResult, RejectionItem
from app.integrations.sefin.errors import ProviderHttpClientError, ProviderServerError, ProviderTimeoutError

NFSE_NS = "http://www.sped.fazenda.gov.br/nfse"
_PARSER = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False)


class MockNfseProvider:
    name = "mock"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_dps: dict[str, str] = {}
        self._by_key: dict[str, NfseResult] = {}
        self._counter = 0
        self.calls: list[str] = []
        self.schema_layout: str | None = None

    def reset(self) -> None:
        with self._lock:
            self.schema_layout = None
            self._by_dps.clear()
            self._by_key.clear()
            self._counter = 0
            self.calls.clear()

    def _make_nfse(self, dps_xml: bytes, dps_id: str) -> NfseResult:
        self._counter += 1
        n = str(self._counter)
        cmun = dps_id[3:10]
        insc = dps_id[11:25]
        now = datetime.now(UTC).replace(microsecond=0)
        rnd = int(hashlib.sha256(dps_id.encode()).hexdigest(), 16) % 10**9
        body = f"{cmun}2{dps_id[10]}{insc}{int(n):013d}{now:%y%m}{rnd:09d}"
        chave = body + str(sum(int(c) for c in body) % 10)  # 50 dígitos
        root = etree.Element(f"{{{NFSE_NS}}}NFSe", nsmap={None: NFSE_NS})
        root.set("versao", "1.01")
        inf = etree.SubElement(root, f"{{{NFSE_NS}}}infNFSe")
        inf.set("Id", f"NFS{chave}")
        etree.SubElement(inf, f"{{{NFSE_NS}}}xLocEmi").text = "SIMULADO"
        etree.SubElement(inf, f"{{{NFSE_NS}}}nNFSe").text = n
        etree.SubElement(inf, f"{{{NFSE_NS}}}dhProc").text = now.isoformat()
        etree.SubElement(inf, f"{{{NFSE_NS}}}xOutInf").text = "NFS-e SIMULADA - SEM VALOR FISCAL"
        emit = etree.SubElement(inf, f"{{{NFSE_NS}}}emit")
        etree.SubElement(emit, f"{{{NFSE_NS}}}CNPJ").text = insc
        etree.SubElement(emit, f"{{{NFSE_NS}}}xNome").text = "EMITENTE SIMULADO"
        val = etree.SubElement(inf, f"{{{NFSE_NS}}}valores")
        dps = etree.fromstring(dps_xml, _PARSER)
        v_serv = dps.findtext(f".//{{{NFSE_NS}}}vServ")
        p_aliq = dps.findtext(f".//{{{NFSE_NS}}}tribMun/{{{NFSE_NS}}}pAliq")
        if dps.findtext(f".//{{{NFSE_NS}}}tpRetISSQN") != "1" and p_aliq:
            # Como a SEFIN (NFS-e nº 125/134): vISSQN = vBC x pAliqAplic e vLiq = vServ - retenções.
            v_iss = withheld_issqn(Decimal(v_serv), Decimal(p_aliq))
            for tag, value in (
                ("vBC", v_serv),
                ("pAliqAplic", p_aliq),
                ("vISSQN", format_amount(v_iss)),
                ("vTotalRet", format_amount(v_iss)),
            ):
                etree.SubElement(val, f"{{{NFSE_NS}}}{tag}").text = value
            v_serv = format_amount(Decimal(v_serv) - v_iss)
        etree.SubElement(val, f"{{{NFSE_NS}}}vLiq").text = v_serv
        inf.append(etree.fromstring(dps_xml, _PARSER))
        xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
        return NfseResult(access_key=chave, nfse_xml=xml, nfse_number=n, processed_at=now)

    def _schema_rejection(self, inf: etree._Element) -> IssueResult | None:
        if self.schema_layout not in ("nt004", "nt009"):
            return None
        has_fin = inf.find(f"{{{NFSE_NS}}}finNFSe") is not None
        has_dest = inf.find(f"{{{NFSE_NS}}}indDest") is not None
        if self.schema_layout == "nt009" and not has_fin:
            child, expected = "cLocEmi", "cMotivoEmisTI, finNFSe"
        elif self.schema_layout == "nt009" and not has_dest:
            child, expected = "serv", "indDest"
        elif self.schema_layout == "nt004" and has_fin:
            child, expected = "finNFSe", "cMotivoEmisTI, chNFSeRej, cLocEmi"
        else:
            return None
        return IssueResult(
            success=False,
            http_status=400,
            rejections=[
                RejectionItem(
                    "E1235",
                    "Falha no esquema XML do DF-e.",
                    f"The element 'infDPS' in namespace '{NFSE_NS}' has invalid child element '{child}' in namespace "
                    f"'{NFSE_NS}'. List of possible elements expected: '{expected}' in namespace '{NFSE_NS}'.",
                )
            ],
        )

    def issue(self, signed_dps_xml: bytes, *, correlation_id: str) -> IssueResult:
        root = etree.fromstring(signed_dps_xml, _PARSER)
        inf = root.find(f"{{{NFSE_NS}}}infDPS")
        dps_id = inf.get("Id")
        desc = inf.findtext(f".//{{{NFSE_NS}}}xDescServ") or ""
        self.calls.append(dps_id)
        schema_error = self._schema_rejection(inf)
        if schema_error is not None:
            return schema_error
        with self._lock:
            if dps_id in self._by_dps:
                return IssueResult(
                    success=False,
                    http_status=400,
                    rejections=[
                        RejectionItem(
                            "E0014",
                            "Conjunto de Série, Número, Código do Município Emissor e CNPJ/CPF informado "
                            "nesta DPS já existe em uma NFS-e gerada a partir de uma DPS enviada anteriormente.",
                        )
                    ],
                )
            if "[MOCK-REJEITAR]" in desc:
                return IssueResult(
                    success=False,
                    http_status=400,
                    rejections=[
                        RejectionItem("E9999", "Rejeição simulada pelo provedor mock.", "Marcador [MOCK-REJEITAR]")
                    ],
                )
            if "[MOCK-500]" in desc:
                raise ProviderServerError("SEFIN indisponível (HTTP 500).", status_code=500)
            if "[MOCK-TIMEOUT-NP]" in desc:
                raise ProviderTimeoutError("Tempo de resposta esgotado; processamento incerto.")
            result = self._make_nfse(signed_dps_xml, dps_id)
            self._by_dps[dps_id] = result.access_key
            self._by_key[result.access_key] = result
            if "[MOCK-TIMEOUT]" in desc:
                raise ProviderTimeoutError("Tempo de resposta esgotado; processamento incerto.")
            return IssueResult(
                success=True,
                access_key=result.access_key,
                nfse_xml=result.nfse_xml,
                nfse_number=result.nfse_number,
                processed_at=result.processed_at,
                http_status=201,
            )

    def get_by_access_key(self, access_key: str, *, correlation_id: str) -> NfseResult:
        with self._lock:
            if access_key not in self._by_key:
                raise ProviderHttpClientError("NFS-e não encontrada (HTTP 404).", status_code=404)
            return self._by_key[access_key]

    def find_access_key_by_dps(self, dps_id: str, *, correlation_id: str) -> str | None:
        with self._lock:
            return self._by_dps.get(dps_id)


_mock_singleton = MockNfseProvider()


def get_mock_provider() -> MockNfseProvider:
    return _mock_singleton
