"""Montagem determinística do XML da DPS (leiaute SNNFSe v1.01).

Fonte de verdade: XSD oficial em backend/xsd/v1.01 e docs/DPS_MAPPING.md.
Nenhum elemento é emitido sem estar mapeado nesse documento (sem tags inventadas).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from lxml import etree

from app.domain.idempotency import build_dps_id
from app.domain.rules import format_amount, format_rate, normalize_cep, only_digits

NFSE_NS = "http://www.sped.fazenda.gov.br/nfse"

_REPLACEMENTS = {
    "–": "-",
    "—": "-",
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
    "…": "...",
    " ": " ",
    "•": "-",
}


def sanitize(text: str | None, *, multiline: bool = False, max_len: int | None = None) -> str:
    """Normaliza texto para os tipos TSString/TSStringComQuebraDeLinha (faixa Latin-1, sem
    espaço nas extremidades). Caracteres fora de Latin-1 são decompostos (NFKD) ou removidos."""
    s = text or ""
    for k, v in _REPLACEMENTS.items():
        s = s.replace(k, v)
    out = []
    for ch in s:
        if ord(ch) <= 0xFF:
            out.append(ch)
        else:
            base = unicodedata.normalize("NFKD", ch)
            out.append("".join(c for c in base if ord(c) <= 0xFF and not unicodedata.combining(c)))
    s = "".join(out)
    if multiline:
        s = "\n".join(" ".join(line.split()) for line in s.replace("\r\n", "\n").split("\n"))
        s = re.sub(r"\n{3,}", "\n\n", s).strip()
    else:
        s = " ".join(s.split())
    if max_len:
        s = s[:max_len].rstrip()
    return s


@dataclass(frozen=True)
class DpsIssuer:
    cnpj: str
    ibge_code: str
    municipal_registration: str | None
    phone: str | None
    email: str | None
    simples_option: str
    tax_regime: str | None
    special_tax_regime: str
    total_tax_sn_percent: Decimal | None


@dataclass(frozen=True)
class DpsTaker:
    tax_id: str
    legal_name: str
    email: str | None
    ibge_code: str | None
    zip_code: str | None
    street: str | None
    number: str | None
    complement: str | None
    district: str | None
    include_address: bool


@dataclass(frozen=True)
class DpsService:
    national_tax_code: str
    municipal_tax_code: str | None
    nbs_code: str | None
    description: str
    issqn_tax_type: str
    issqn_withholding_type: str
    service_city_ibge: str
    # pAliq: só quando há retenção (ME/EPP + SN: E0621 obriga, E0625 proíbe sem retenção).
    issqn_rate: Decimal | None = None


@dataclass(frozen=True)
class DpsData:
    tp_amb: str
    dh_emi: datetime
    app_version: str
    series: str
    number: int
    competence_date: date
    layout_version: str
    issuer: DpsIssuer
    taker: DpsTaker
    service: DpsService
    amount: Decimal
    # nt004 = leiaute em produção (NT 004 v2.0); nt009 = XSD da produção restrita de 20/10/2026 (ver config).
    layout: str = "nt004"

    @property
    def dps_id(self) -> str:
        return build_dps_id(self.issuer.ibge_code, self.issuer.cnpj, self.series, self.number)


def _sub(parent: etree._Element, tag: str, text: str | None = None) -> etree._Element:
    el = etree.SubElement(parent, f"{{{NFSE_NS}}}{tag}")
    if text is not None:
        el.text = text
    return el


def format_dh_emi(dt: datetime) -> str:
    """TSDateTimeUTC: AAAA-MM-DDThh:mm:ss+hh:mm (sem frações de segundo)."""
    if dt.tzinfo is None:
        raise ValueError("dhEmi precisa de fuso horário.")
    s = dt.replace(microsecond=0).isoformat()
    return s


def build_dps_element(d: DpsData) -> etree._Element:
    root = etree.Element(f"{{{NFSE_NS}}}DPS", nsmap={None: NFSE_NS})
    root.set("versao", d.layout_version)
    inf = _sub(root, "infDPS")
    inf.set("Id", d.dps_id)

    _sub(inf, "tpAmb", d.tp_amb)
    _sub(inf, "dhEmi", format_dh_emi(d.dh_emi))
    _sub(inf, "verAplic", sanitize(d.app_version, max_len=20))
    _sub(inf, "serie", str(int(d.series)))
    _sub(inf, "nDPS", str(d.number))
    _sub(inf, "dCompet", d.competence_date.isoformat())
    _sub(inf, "tpEmit", "1")  # 1 - Prestador
    if d.layout == "nt009":
        # NT 009: finNFSe passa a ser obrigatório em infDPS (logo depois de tpEmit/cMotivoEmisTI); 0 = NFS-e regular.
        _sub(inf, "finNFSe", "0")
    _sub(inf, "cLocEmi", d.issuer.ibge_code)

    # prest: emitente = prestador -> xNome e end NÃO devem ser informados (E0121).
    prest = _sub(inf, "prest")
    _sub(prest, "CNPJ", only_digits(d.issuer.cnpj))
    if d.issuer.municipal_registration:
        _sub(prest, "IM", sanitize(d.issuer.municipal_registration, max_len=15))
    phone = only_digits(d.issuer.phone)
    if 6 <= len(phone) <= 20:
        _sub(prest, "fone", phone)
    if d.issuer.email:
        _sub(prest, "email", sanitize(d.issuer.email, max_len=80))
    reg = _sub(prest, "regTrib")
    _sub(reg, "opSimpNac", d.issuer.simples_option)
    if d.issuer.simples_option == "3" and d.issuer.tax_regime:  # E0162: proibido para MEI e não optante
        _sub(reg, "regApTribSN", d.issuer.tax_regime)
    _sub(reg, "regEspTrib", d.issuer.special_tax_regime)

    toma = _sub(inf, "toma")
    tax_id = only_digits(d.taker.tax_id)
    _sub(toma, "CNPJ" if len(tax_id) == 14 else "CPF", tax_id)
    _sub(toma, "xNome", sanitize(d.taker.legal_name, max_len=300))
    if d.taker.include_address:
        end = _sub(toma, "end")
        nac = _sub(end, "endNac")
        _sub(nac, "cMun", d.taker.ibge_code)
        _sub(nac, "CEP", normalize_cep(d.taker.zip_code))
        _sub(end, "xLgr", sanitize(d.taker.street, max_len=255))
        _sub(end, "nro", sanitize(d.taker.number, max_len=60))
        if d.taker.complement and sanitize(d.taker.complement):
            _sub(end, "xCpl", sanitize(d.taker.complement, max_len=156))
        _sub(end, "xBairro", sanitize(d.taker.district, max_len=60))
    if d.taker.email:
        _sub(toma, "email", sanitize(d.taker.email, max_len=80))

    if d.layout == "nt009":
        # NT 009 release 2 (XSD de 24/11/2026): indDest obrigatório na raiz, depois de toma. 0 = o destinatário
        # é o próprio tomador/adquirente (é o caso do emissor: sem grupo dest).
        _sub(inf, "indDest", "0")

    serv = _sub(inf, "serv")
    loc = _sub(serv, "locPrest")
    _sub(loc, "cLocPrestacao", d.service.service_city_ibge)
    cserv = _sub(serv, "cServ")
    _sub(cserv, "cTribNac", only_digits(d.service.national_tax_code))
    if d.service.municipal_tax_code:
        _sub(cserv, "cTribMun", d.service.municipal_tax_code)
    description = sanitize(d.service.description, multiline=True, max_len=2000)
    if d.layout != "nt009":
        _sub(cserv, "xDescServ", description)
    if d.service.nbs_code:
        _sub(cserv, "cNBS", only_digits(d.service.nbs_code))
    if d.layout == "nt009":
        # NT 009: xDescServ é o ÚLTIMO elemento de cServ (cTribNac, cTribMun, cNBS, cIntContrib, xDescServ).
        _sub(cserv, "xDescServ", description)

    valores = _sub(inf, "valores")
    vsp = _sub(valores, "vServPrest")
    _sub(vsp, "vServ", format_amount(d.amount))
    trib = _sub(valores, "trib")
    tmun = _sub(trib, "tribMun")
    _sub(tmun, "tribISSQN", d.service.issqn_tax_type)
    if d.issuer.simples_option == "2" and d.service.issqn_withholding_type != "1":
        # MEI: tpRetISSQN só pode ser 1 (E0583) e pAliq é proibido (E0600).
        raise ValueError("MEI não pode ter ISSQN retido (tpRetISSQN deve ser 1; E0583).")
    _sub(tmun, "tpRetISSQN", d.service.issqn_withholding_type)
    if d.service.issqn_withholding_type == "1":
        # pAliq omitido: ME/EPP com apuração pelo SN e ISS não retido (E0625/E0631 proíbem).
        if d.service.issqn_rate is not None:
            raise ValueError("pAliq não pode ser enviado sem retenção do ISSQN (E0625).")
    else:
        # Retido (ME/EPP + SN): alíquota do ISS na faixa do Simples é obrigatória (E0621/E0628).
        if d.service.issqn_rate is None:
            raise ValueError("Retenção do ISSQN exige a alíquota (pAliq) (E0621).")
        _sub(tmun, "pAliq", format_rate(d.service.issqn_rate))
    tot = _sub(trib, "totTrib")
    if d.issuer.simples_option == "2":
        # MEI: pTotTribSN é proibido (E0710) e não há alíquota efetiva do Simples (o DAS-MEI é fixo). O Anexo I
        # não impõe qual opção do choice usar: adota-se indTotTrib=0 ("não informar valor estimado", Decreto
        # 8.264/2014), que o XSD aceita. Confirmar na homologação oficial (docs/DPS_MAPPING.md).
        _sub(tot, "indTotTrib", "0")
    else:
        # ME/EPP: indTotTrib proibido (E0712) -> percentual aproximado do Simples Nacional.
        _sub(tot, "pTotTribSN", format_amount(d.issuer.total_tax_sn_percent or Decimal("0")))
    return root


def serialize(root: etree._Element) -> bytes:
    """UTF-8, com declaração XML, sem pretty-print (sem nós de espaço em branco)."""
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def build_dps_xml(d: DpsData) -> bytes:
    return serialize(build_dps_element(d))
