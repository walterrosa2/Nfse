"""T09.02 — XML válido, campo obrigatório ausente, formato inválido, schema incompatível + assinatura."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from cryptography.hazmat.primitives.serialization import pkcs12
from lxml import etree

from app.services.dps_xml_service import (
    NFSE_NS,
    DpsData,
    DpsIssuer,
    DpsService,
    DpsTaker,
    build_dps_element,
    build_dps_xml,
    sanitize,
    serialize,
)
from app.services.xml_signer import sign_xml, verify_xml_signature
from app.services.xsd_validation_service import validate_xml
from tests.conftest import CERT_PASSWORD

BRT = timezone(timedelta(hours=-3))


def sample(**kw) -> DpsData:
    base = DpsData(
        tp_amb="2",
        dh_emi=datetime(2026, 10, 6, 10, 0, tzinfo=BRT),
        app_version="ENTHUS-NFSE-0.1",
        series="1",
        number=1,
        competence_date=date(2026, 10, 1),
        layout_version="1.01",
        issuer=DpsIssuer("10000001000190", "3170206", None, None, "ia@enthus.test", "3", "1", "0", Decimal("6.00")),
        taker=DpsTaker(
            "11000111000114",
            "EMPRESA ALFA CONSTRUCOES LTDA",
            "financeiro@alfa.example",
            "3170206",
            "38400058",
            "AVENIDA CENTRAL",
            "100",
            None,
            "CENTRO",
            True,
        ),
        service=DpsService(
            "080201", None, "122051900", "Treinamento e implantação de soluções baseadas em IA", "1", "1", "3170206"
        ),
        amount=Decimal("3000.00"),
    )
    return replace(base, **kw)


def q(tag):
    return f"{{{NFSE_NS}}}{tag}"


def test_xml_valido_contra_xsd_oficial():
    assert validate_xml(build_dps_xml(sample())) == []


def test_xml_deterministico():
    assert build_dps_xml(sample()) == build_dps_xml(sample())


def test_prestador_sem_xnome_e_sem_endereco_e0121():
    root = build_dps_element(sample())
    prest = root.find(f"{q('infDPS')}/{q('prest')}")
    assert prest.find(q("xNome")) is None and prest.find(q("end")) is None


def test_mei_simples_sem_indtottrib_usa_ptottribsn():
    root = build_dps_element(sample())
    tot = root.find(f".//{q('totTrib')}")
    assert tot.findtext(q("pTotTribSN")) == "6.00" and tot.find(q("indTotTrib")) is None
    assert root.find(f".//{q('pAliq')}") is None


def test_endereco_tomador_omitido_quando_incompleto():
    root = build_dps_element(sample(taker=replace(sample().taker, include_address=False)))
    assert root.find(f".//{q('toma')}/{q('end')}") is None
    assert validate_xml(serialize(root)) == []


def test_campo_obrigatorio_ausente_e_recusado():
    root = build_dps_element(sample())
    cserv = root.find(f".//{q('cServ')}")
    cserv.remove(cserv.find(q("xDescServ")))
    errors = validate_xml(serialize(root))
    assert errors and any("xDescServ" in e.message or "cNBS" in e.message for e in errors)


def test_formato_invalido_e_recusado():
    xml = build_dps_xml(sample(service=replace(sample().service, nbs_code="12345")))
    errors = validate_xml(xml)
    assert errors and any("cNBS" in e.message for e in errors)


def test_schema_incompativel_versao_e_namespace():
    root = build_dps_element(sample())
    root.set("versao", "2.00")
    assert validate_xml(serialize(root))
    bad_ns = build_dps_xml(sample()).replace(NFSE_NS.encode(), b"http://example.com/outro")
    assert validate_xml(bad_ns)


def test_xml_mal_formado():
    errs = validate_xml(b"<DPS><infDPS></DPS>")
    assert errs and "mal formado" in errs[0].message


def test_sanitize_latin1_e_espacos():
    assert sanitize("  Etapa – 1  “IA”  ") == 'Etapa - 1 "IA"'
    assert sanitize("linha 1\r\n\r\n\r\nlinha 2", multiline=True) == "linha 1\n\nlinha 2"
    assert sanitize("x" * 30, max_len=10) == "x" * 10


@pytest.mark.parametrize("alg", ["sha1", "sha256"])
def test_assinatura_enveloped_valida_e_sem_prefixo(cert_files, alg):
    pfx, _ = cert_files
    key, cert, _ = pkcs12.load_key_and_certificates(pfx.read_bytes(), CERT_PASSWORD.encode())
    signed = sign_xml(build_dps_xml(sample()), key, cert, algorithm=alg)
    assert validate_xml(signed) == []
    assert verify_xml_signature(signed)
    assert b"ds:" not in signed  # E1228: prefixo de namespace proibido
    root = etree.fromstring(signed)
    assert etree.QName(root[1]).localname == "Signature"  # irmão de infDPS
    ref = root.find(".//{http://www.w3.org/2000/09/xmldsig#}Reference")
    assert ref.get("URI") == "#" + root[0].get("Id")


def test_assinatura_detecta_adulteracao(cert_files):
    pfx, _ = cert_files
    key, cert, _ = pkcs12.load_key_and_certificates(pfx.read_bytes(), CERT_PASSWORD.encode())
    signed = sign_xml(build_dps_xml(sample()), key, cert)
    assert not verify_xml_signature(signed.replace(b"3000.00", b"3900.00"))


def _xmlsec_verify(signed: bytes) -> bool:
    """Verificação por implementação independente (libxmlsec1)."""
    import base64 as b64

    import xmlsec
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding

    doc = etree.fromstring(signed)
    xmlsec.tree.add_ids(doc, ["Id"])
    der = b64.b64decode(doc.find(".//{http://www.w3.org/2000/09/xmldsig#}X509Certificate").text)
    ctx = xmlsec.SignatureContext()
    ctx.key = xmlsec.Key.from_memory(
        x509.load_der_x509_certificate(der).public_bytes(Encoding.PEM), xmlsec.constants.KeyDataFormatCertPem
    )
    try:
        ctx.verify(xmlsec.tree.find_node(doc, xmlsec.constants.NodeSignature))
    except xmlsec.Error:
        return False
    return True


@pytest.mark.parametrize("alg", ["sha1", "sha256"])
def test_assinatura_valida_no_xmlsec_regressao_e0714(cert_files, alg):
    """Regressão E0714: C14N com xmlns="" espúrio gerava digest divergente do verificador da SEFIN."""
    pfx, _ = cert_files
    key, cert, _ = pkcs12.load_key_and_certificates(pfx.read_bytes(), CERT_PASSWORD.encode())
    signed = sign_xml(
        build_dps_xml(sample(issuer=replace(sample().issuer, phone="34999990001"))), key, cert, algorithm=alg
    )
    assert _xmlsec_verify(signed)
    assert not _xmlsec_verify(signed.replace(b"3000.00", b"3900.00"))


# ---------------------------------------------------------------- retenção do ISS pelo tomador
def _retido(rate=Decimal("3.06")) -> DpsData:
    return sample(service=replace(sample().service, issqn_withholding_type="2", issqn_rate=rate))


def test_iss_retido_envia_paliq_apos_tpretissqn_e0621():
    root = build_dps_element(_retido())
    tmun = root.find(f".//{q('tribMun')}")
    assert [etree.QName(e).localname for e in tmun] == ["tribISSQN", "tpRetISSQN", "pAliq"]
    assert tmun.findtext(q("tpRetISSQN")) == "2" and tmun.findtext(q("pAliq")) == "3.06"
    # tomador com endereço nacional (E0237) e totTrib do Simples mantido
    assert root.find(f".//{q('toma')}/{q('end')}/{q('endNac')}") is not None
    assert root.findtext(f".//{q('pTotTribSN')}") == "6.00"
    assert validate_xml(serialize(root)) == []


def test_iss_retido_sem_aliquota_e_recusado():
    with pytest.raises(ValueError, match="E0621"):
        build_dps_xml(_retido(rate=None))


def test_aliquota_sem_retencao_e_recusada_e0625():
    with pytest.raises(ValueError, match="E0625"):
        build_dps_xml(sample(service=replace(sample().service, issqn_rate=Decimal("3.06"))))
