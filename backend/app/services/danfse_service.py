"""PDF da NFS-e para envio ao tomador.

1) DANFSe oficial: GET {ADN}/danfse/{chave} com mTLS (Ambiente de Dados Nacional).
2) Fallback: documento auxiliar gerado localmente a partir do XML OFICIAL retornado pela SEFIN
   (o documento fiscal válido é sempre o XML, que também segue anexado ao e-mail).
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

import httpx
from loguru import logger
from lxml import etree
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from sqlalchemy.orm import object_session

from app.core.config import Settings, get_settings
from app.models import IssuerCompany, NfseIssue
from app.services.certificate_service import CertificateError, load_certificate, pem_files
from app.services.storage_service import XmlStorage

NS = "{http://www.sped.fazenda.gov.br/nfse}"
_PARSER = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False)
# Endereço público de consulta (o usuário informa a chave de acesso na página).
CONSULTA_URL = "https://www.nfse.gov.br/ConsultaPublica"


@dataclass(frozen=True)
class PdfResult:
    content: bytes
    source: str  # OFICIAL | LOCAL


def fetch_official(access_key: str, settings: Settings, *, attempts: int = 2, issuer=None) -> bytes | None:
    try:
        cert = load_certificate(settings, issuer)
    except CertificateError as exc:
        logger.warning("DANFSe oficial indisponível (certificado): {e}", e=exc)
        return None
    url = f"{settings.adn_base_url}/danfse/{access_key}"
    with pem_files(cert) as (cp, kp), httpx.Client(cert=(cp, kp), timeout=60) as client:
        for i in range(attempts):
            try:
                r = client.get(url)
            except httpx.HTTPError as exc:
                logger.warning("DANFSe oficial falhou ({t}), tentativa {i}", t=type(exc).__name__, i=i + 1)
                continue
            if r.status_code == 200 and r.content.startswith(b"%PDF"):
                return r.content
            logger.warning("DANFSe oficial HTTP {s}, tentativa {i}", s=r.status_code, i=i + 1)
    return None


def _issuer_of(issue: NfseIssue):
    db = object_session(issue)
    return db.get(IssuerCompany, issue.issuer_id) if db is not None else None


def get_pdf(issue: NfseIssue, settings: Settings | None = None, storage: XmlStorage | None = None) -> PdfResult:
    settings = settings or get_settings()
    storage = storage or XmlStorage(settings.xml_storage_dir)
    comp = issue.pre_issue.competence_month
    name = f"NFS{issue.access_key}"
    try:  # o DANFSe oficial, uma vez obtido, é reaproveitado; o local não (tenta-se o oficial de novo)
        return PdfResult(storage.read(f"pdf/{comp}/{name}-OFICIAL.pdf"), "OFICIAL")
    except (FileNotFoundError, ValueError):
        pass
    pdf, source = None, "LOCAL"
    if settings.danfse_source != "local" and settings.nfse_provider == "sefin" and issue.access_key:
        pdf = fetch_official(issue.access_key, settings, issuer=_issuer_of(issue))
        source = "OFICIAL" if pdf else "LOCAL"
    if pdf is None:
        if settings.danfse_source == "oficial":
            raise RuntimeError("DANFSe oficial indisponível no momento.")
        pdf = render_local(storage.read(issue.nfse_xml_storage_ref))
    storage.save("pdf", comp, f"{name}-{source}", pdf, ext="pdf")
    return PdfResult(pdf, source)


# ---------------------------------------------------------------- PDF local
def _t(el, path: str) -> str:
    if el is None:
        return ""
    return (el.findtext("/".join(NS + part for part in path.split("/"))) or "").strip()


def _money(v: str) -> str:
    if not v:
        return "-"
    q = f"{Decimal(v):,.2f}"
    return "R$ " + q.replace(",", "X").replace(".", ",").replace("X", ".")


def _percent(v: str) -> str:
    return f"{Decimal(v):.2f}".replace(".", ",") + " %" if v else "-"


def _doc(v: str) -> str:
    if len(v) == 14:
        return f"{v[:2]}.{v[2:5]}.{v[5:8]}/{v[8:12]}-{v[12:]}"
    if len(v) == 11:
        return f"{v[:3]}.{v[3:6]}.{v[6:9]}-{v[9:]}"
    return v


def _cep(v: str) -> str:
    return f"{v[:5]}-{v[5:]}" if len(v) == 8 else (v or "-")


def _dt(v: str) -> str:
    try:
        return datetime.fromisoformat(v).strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return v


def _date(v: str) -> str:
    try:
        return datetime.fromisoformat(v).strftime("%d/%m/%Y")
    except ValueError:
        return v


def parse_nfse(xml: bytes) -> dict:
    root = etree.fromstring(xml, _PARSER)
    inf = root.find(f"{NS}infNFSe")
    dps = inf.find(f".//{NS}infDPS")
    emit, toma = inf.find(f"{NS}emit"), dps.find(f"{NS}toma")
    tend = toma.find(f"{NS}end") if toma is not None else None
    eend = emit.find(f"{NS}enderNac") if emit is not None else None
    chave = (inf.get("Id") or "")[3:]
    return {
        "chave": chave,
        "numero": _t(inf, "nNFSe"),
        "dh_proc": _dt(_t(inf, "dhProc")),
        "competencia": _date(_t(dps, "dCompet")),
        "serie": _t(dps, "serie"),
        "n_dps": _t(dps, "nDPS"),
        "dh_emi": _dt(_t(dps, "dhEmi")),
        "amb": "Produção" if _t(dps, "tpAmb") == "1" else "HOMOLOGAÇÃO - SEM VALOR FISCAL",
        "loc_emi": _t(inf, "xLocEmi"),
        "emit_nome": _t(emit, "xNome"),
        "emit_doc": _doc(_t(emit, "CNPJ") or _t(emit, "CPF")),
        "emit_end": ", ".join(x for x in (_t(eend, "xLgr"), _t(eend, "nro"), _t(eend, "xBairro")) if x),
        "emit_mun": f"{_t(inf, 'xLocEmi')} / {_t(eend, 'UF')}",
        "emit_cep": _cep(_t(eend, "CEP")),
        "emit_email": _t(emit, "email"),
        "emit_fone": _t(emit, "fone"),
        "toma_nome": _t(toma, "xNome"),
        "toma_doc": _doc(_t(toma, "CNPJ") or _t(toma, "CPF")),
        "toma_end": ", ".join(
            x for x in (_t(tend, "xLgr"), _t(tend, "nro"), _t(tend, "xCpl"), _t(tend, "xBairro")) if x
        )
        or "-",
        "toma_cep": _cep(_t(tend, "endNac/CEP")),
        "toma_email": _t(toma, "email") or "-",
        "ctrib": ".".join((lambda c: [c[:2], c[2:4], c[4:]])(_t(dps, "serv/cServ/cTribNac"))),
        "xtrib": _t(inf, "xTribNac"),
        "nbs": (lambda n: f"{n[0]}.{n[1:5]}.{n[5:7]}.{n[7:]}" if len(n) == 9 else n)(_t(dps, "serv/cServ/cNBS")),
        "desc": _t(dps, "serv/cServ/xDescServ"),
        "loc_prest": _t(inf, "xLocPrestacao"),
        "loc_incid": _t(inf, "xLocIncid"),
        "trib_issqn": {"1": "Operação Tributável", "2": "Imunidade", "3": "Exportação", "4": "Não Incidência"}.get(
            _t(dps, "valores/trib/tribMun/tribISSQN"), "-"
        ),
        "ret_issqn": {"1": "Não Retido", "2": "Retido pelo Tomador", "3": "Retido pelo Intermediário"}.get(
            _t(dps, "valores/trib/tribMun/tpRetISSQN"), "-"
        ),
        "v_serv": _money(_t(dps, "valores/vServPrest/vServ")),
        "v_liq": _money(_t(inf, "valores/vLiq")),
        "p_trib_sn": _t(dps, "valores/trib/totTrib/pTotTribSN"),
        "retido": _t(dps, "valores/trib/tribMun/tpRetISSQN") in {"2", "3"},
        "v_bc": _money(_t(inf, "valores/vBC")),
        "p_aliq": _percent(_t(inf, "valores/pAliqAplic") or _t(dps, "valores/trib/tribMun/pAliq")),
        "v_issqn": _money(_t(inf, "valores/vISSQN")),
        "v_total_ret": _money(_t(inf, "valores/vTotalRet")),
    }


def withholding_summary(xml: bytes) -> dict:
    """Valores OFICIAIS de retenção da NFS-e (para o e-mail de faturamento)."""
    d = parse_nfse(xml)
    return {"retido": d["retido"], "v_issqn": d["v_issqn"] if d["retido"] else "R$ 0,00", "v_liq": d["v_liq"]}


def render_local(xml: bytes) -> bytes:
    d = parse_nfse(xml)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"NFS-e {d['numero']}")
    w, h = A4
    x0, y = 15 * mm, h - 15 * mm
    width = w - 30 * mm

    def box(title: str, rows: list[tuple[str, str]], cols: int = 2) -> None:
        nonlocal y
        line_h = 9.5 * mm
        nrows = (len(rows) + cols - 1) // cols
        height = 6 * mm + nrows * line_h
        c.setStrokeColor(colors.HexColor("#9aa5a1"))
        c.rect(x0, y - height, width, height)
        c.setFillColor(colors.HexColor("#e7efed"))
        c.rect(x0, y - 6 * mm, width, 6 * mm, fill=1, stroke=0)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(x0 + 2 * mm, y - 4.2 * mm, title)
        cw = width / cols
        for i, (label, value) in enumerate(rows):
            cx = x0 + (i % cols) * cw + 2 * mm
            cy = y - 6 * mm - (i // cols) * line_h - 3.6 * mm
            c.setFont("Helvetica", 6.5)
            c.setFillColor(colors.HexColor("#5b6461"))
            c.drawString(cx, cy, label)
            c.setFillColor(colors.black)
            c.setFont("Helvetica-Bold" if label.startswith("Valor") else "Helvetica", 8.5)
            c.drawString(cx, cy - 4 * mm, (value or "-")[: int(cw / 1.75)])
        y -= height + 3 * mm

    # Cabeçalho
    c.setFont("Helvetica-Bold", 13)
    c.drawString(x0, y - 5 * mm, "DANFSe - Documento Auxiliar da NFS-e")
    c.setFont("Helvetica", 8)
    c.drawString(x0, y - 10 * mm, f"Município emissor: {d['loc_emi']}   ·   Ambiente: {d['amb']}")
    qr = QrCodeWidget(CONSULTA_URL)
    b = qr.getBounds()
    s = 24 * mm
    dr = Drawing(s, s, transform=[s / (b[2] - b[0]), 0, 0, s / (b[3] - b[1]), 0, 0])
    dr.add(qr)
    dr.drawOn(c, x0 + width - s, y - s + 2 * mm)
    y -= 14 * mm
    c.setFont("Helvetica", 7)
    c.drawString(x0, y, "CHAVE DE ACESSO")
    c.setFont("Courier-Bold", 9.5)
    c.drawString(x0, y - 4 * mm, " ".join(d["chave"][i : i + 5] for i in range(0, len(d["chave"]), 5)))
    y -= 13 * mm

    box(
        "IDENTIFICAÇÃO DA NFS-e",
        [
            ("Número da NFS-e", d["numero"]),
            ("Competência", d["competencia"]),
            ("Data/hora de emissão da NFS-e", d["dh_proc"]),
            ("Série / Número da DPS", f"{d['serie']} / {d['n_dps']}"),
            ("Data/hora de emissão da DPS", d["dh_emi"]),
            ("Situação", "NFS-e Gerada"),
        ],
        cols=3,
    )
    box(
        "PRESTADOR DO SERVIÇO",
        [
            ("Nome / Razão social", d["emit_nome"]),
            ("CNPJ/CPF", d["emit_doc"]),
            ("Endereço", d["emit_end"]),
            ("Município / UF", d["emit_mun"]),
            ("CEP", d["emit_cep"]),
            ("E-mail / Telefone", f"{d['emit_email']}  {d['emit_fone']}"),
        ],
    )
    box(
        "TOMADOR DO SERVIÇO",
        [
            ("Nome / Razão social", d["toma_nome"]),
            ("CNPJ/CPF", d["toma_doc"]),
            ("Endereço", d["toma_end"]),
            ("CEP", d["toma_cep"]),
            ("E-mail", d["toma_email"]),
        ],
    )
    box(
        "SERVIÇO PRESTADO",
        [
            ("Código de tributação nacional", d["ctrib"]),
            ("Código NBS", d["nbs"]),
            ("Local da prestação", d["loc_prest"]),
            ("Município de incidência do ISSQN", d["loc_incid"]),
        ],
    )
    # Descrição (multilinha)
    c.setFont("Helvetica", 6.5)
    c.setFillColor(colors.HexColor("#5b6461"))
    c.drawString(x0 + 2 * mm, y - 3 * mm, "Descrição do serviço")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 8.5)
    ty = y - 7.5 * mm
    for para in d["desc"].split("\n"):
        line = ""
        for word in para.split():
            if c.stringWidth(f"{line} {word}", "Helvetica", 8.5) > width - 4 * mm:
                c.drawString(x0 + 2 * mm, ty, line)
                ty -= 4 * mm
                line = word
            else:
                line = f"{line} {word}".strip()
        c.drawString(x0 + 2 * mm, ty, line)
        ty -= 4 * mm
    y = ty - 3 * mm
    box(
        "TRIBUTAÇÃO MUNICIPAL (ISSQN) E VALORES",
        [
            ("Tributação do ISSQN", d["trib_issqn"]),
            ("Retenção do ISSQN", d["ret_issqn"]),
            *(
                [
                    ("BC ISSQN", d["v_bc"]),
                    ("Alíquota aplicada", d["p_aliq"]),
                    ("ISSQN retido", d["v_issqn"]),
                    ("Total das retenções", d["v_total_ret"]),
                ]
                if d["retido"]
                else []
            ),
            ("Valor do serviço", d["v_serv"]),
            ("Valor líquido da NFS-e", d["v_liq"]),
        ],
    )
    c.setFont("Helvetica", 7)
    if d["p_trib_sn"]:
        c.drawString(x0, y, f"Tributos aproximados (Simples Nacional): {d['p_trib_sn'].replace('.', ',')}%")
        y -= 5 * mm
    c.setFillColor(colors.HexColor("#5b6461"))
    c.drawString(x0, y, "Documento auxiliar gerado a partir do XML oficial da NFS-e emitido pela SEFIN Nacional.")
    c.drawString(
        x0, y - 4 * mm, "Consulte a autenticidade pela chave de acesso em https://www.nfse.gov.br/ConsultaPublica"
    )
    c.showPage()
    c.save()
    return buf.getvalue()
