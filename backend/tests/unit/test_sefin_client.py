"""T09.03 — provider SEFIN com transporte simulado: sucesso, rejeição, timeout, 500, certificado."""

import base64
import gzip
import json

import httpx
import pytest

from app.core.config import Settings
from app.integrations.sefin.client import SefinNacionalProvider
from app.integrations.sefin.errors import (
    ProviderCertificateError,
    ProviderConnectionError,
    ProviderHttpClientError,
    ProviderProtocolError,
    ProviderServerError,
    ProviderTimeoutError,
)
from app.integrations.sefin.mapper import encode_dps, parse_nfse_xml

NFSE_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?><NFSe xmlns="http://www.sped.fazenda.gov.br/nfse" versao="1.01">'
    b'<infNFSe Id="NFS3170206210000001000190000000000013126101234567891"><nNFSe>131</nNFSe>'
    b"<dhProc>2026-10-06T10:01:00-03:00</dhProc></infNFSe></NFSe>"
)
KEY = "3170206210000001000190000000000013126101234567891"


def gz(b: bytes) -> str:
    return base64.b64encode(gzip.compress(b)).decode()


def provider(cert_files, handler) -> SefinNacionalProvider:
    pfx, pwd = cert_files
    s = Settings(nfse_provider="sefin", nfse_cert_path=str(pfx), nfse_cert_password_file=str(pwd))
    return SefinNacionalProvider(s, transport=httpx.MockTransport(handler))


def test_url_homologacao_e_payload_gzip_b64(cert_files):
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["body"] = json.loads(req.content)
        seen["cid"] = req.headers.get("X-Correlation-ID")
        return httpx.Response(
            201,
            json={
                "chaveAcesso": KEY,
                "nfseXmlGZipB64": gz(NFSE_XML),
                "alertas": [{"Codigo": "A1", "Descricao": "aviso"}],
            },
        )

    r = provider(cert_files, handler).issue(b"<DPS/>", correlation_id="cid-12345678")
    assert seen["url"] == "https://sefin.producaorestrita.nfse.gov.br/SefinNacional/nfse"
    assert gzip.decompress(base64.b64decode(seen["body"]["dpsXmlGZipB64"])) == b"<DPS/>"
    assert seen["cid"] == "cid-12345678"
    assert r.success and r.access_key == KEY and r.nfse_number == "131" and r.nfse_xml == NFSE_XML
    assert r.alerts[0].code == "A1"


def test_rejeicao_fiscal(cert_files):
    def handler(req):
        return httpx.Response(400, json={"erros": [{"Codigo": "E0015", "Descricao": "Competência posterior"}]})

    r = provider(cert_files, handler).issue(b"<DPS/>", correlation_id="c")
    assert not r.success and r.rejections[0].code == "E0015"


def test_rejeicao_campos_minusculos_e_erro_unico(cert_files):
    def handler(req):
        return httpx.Response(400, json={"erro": {"codigo": "E0001", "descricao": "x"}})

    r = provider(cert_files, handler).issue(b"<DPS/>", correlation_id="c")
    assert r.rejections[0].code == "E0001"


@pytest.mark.parametrize(
    "status,exc",
    [
        (500, ProviderServerError),
        (503, ProviderServerError),
        (403, ProviderHttpClientError),
        (401, ProviderHttpClientError),
    ],
)
def test_erros_http(cert_files, status, exc):
    with pytest.raises(exc):
        provider(cert_files, lambda req: httpx.Response(status, text="erro")).issue(b"<DPS/>", correlation_id="c")


def test_sucesso_sem_chave_e_protocolo_invalido(cert_files):
    with pytest.raises(ProviderProtocolError):
        provider(cert_files, lambda req: httpx.Response(201, json={})).issue(b"<DPS/>", correlation_id="c")


def test_timeout_leitura_e_incerto(cert_files):
    def handler(req):
        raise httpx.ReadTimeout("t", request=req)

    with pytest.raises(ProviderTimeoutError) as e:
        provider(cert_files, handler).issue(b"<DPS/>", correlation_id="c")
    assert e.value.processing_uncertain


def test_falha_conexao_nao_e_incerta(cert_files):
    def handler(req):
        raise httpx.ConnectError("recusada", request=req)

    with pytest.raises(ProviderConnectionError) as e:
        provider(cert_files, handler).issue(b"<DPS/>", correlation_id="c")
    assert not e.value.processing_uncertain


def test_certificado_ausente(tmp_path):
    p = SefinNacionalProvider(
        Settings(
            nfse_provider="sefin", nfse_cert_path=str(tmp_path / "x.pfx"), nfse_cert_password_file=str(tmp_path / "p")
        )
    )
    with pytest.raises(ProviderCertificateError):
        p.issue(b"<DPS/>", correlation_id="c")


def test_consulta_dps_e_nfse(cert_files):
    def handler(req: httpx.Request):
        if req.url.path.endswith("/dps/DPS404"):
            return httpx.Response(404)
        if "/dps/" in req.url.path:
            return httpx.Response(200, json={"chaveAcesso": KEY})
        return httpx.Response(200, json={"chaveAcesso": KEY, "nfseXmlGZipB64": gz(NFSE_XML)})

    p = provider(cert_files, handler)
    assert p.find_access_key_by_dps("DPS404", correlation_id="c") is None
    assert p.find_access_key_by_dps("DPS1", correlation_id="c") == KEY
    n = p.get_by_access_key(KEY, correlation_id="c")
    assert n.nfse_number == "131" and n.access_key == KEY


def test_parse_nfse_xml_extrai_chave_do_id():
    n, dh, chave = parse_nfse_xml(NFSE_XML)
    assert n == "131" and chave == KEY and dh.year == 2026


def test_encode_dps_deterministico():
    assert encode_dps(b"<x/>") == encode_dps(b"<x/>")


# ------------------------------------------------------------------ GET /dps: formato do identificador (SefinNacional 1.6.0)
DPS_ID = "DPS317020621000000100019000001000000000000007"
E2400 = {
    "tipoAmbiente": 2,
    "erro": {"codigo": "E2400", "descricao": "Identificador mal formado. O ID da DPS deve conter 42 números."},
}


def _paths(cert_files, responder):
    seen: list[str] = []

    def handler(req: httpx.Request):
        seen.append(req.url.path.rsplit("/", 1)[-1])
        return responder(seen[-1])

    return provider(cert_files, handler), seen


def test_consulta_dps_servidor_atual_aceita_o_id_com_prefixo_em_uma_chamada(cert_files):
    p, seen = _paths(cert_files, lambda i: httpx.Response(200, json={"chaveAcesso": KEY}))
    assert p.find_access_key_by_dps(DPS_ID, correlation_id="c-12345678") == KEY
    assert seen == [DPS_ID]  # produção de hoje: nada muda


def test_consulta_dps_servidor_novo_repete_sem_o_prefixo_so_no_e2400(cert_files):
    def responder(ident):
        return (
            httpx.Response(400, json=E2400)
            if ident.startswith("DPS")
            else httpx.Response(200, json={"chaveAcesso": KEY})
        )

    p, seen = _paths(cert_files, responder)
    assert p.find_access_key_by_dps(DPS_ID, correlation_id="c-12345678") == KEY
    assert seen == [DPS_ID, DPS_ID[3:]] and len(seen[1]) == 42 and seen[1].isdigit()


def test_consulta_dps_servidor_novo_numero_livre(cert_files):
    def responder(ident):
        if ident.startswith("DPS"):
            return httpx.Response(400, json=E2400)
        return httpx.Response(404, json={"erro": {"codigo": "E2404", "descricao": "Não foi gerada uma NFS-e"}})

    p, seen = _paths(cert_files, responder)
    assert p.find_access_key_by_dps(DPS_ID, correlation_id="c-12345678") is None
    assert len(seen) == 2


@pytest.mark.parametrize(
    "resposta",
    [
        httpx.Response(400, json={"erro": {"codigo": "E9999", "descricao": "outra coisa"}}),
        httpx.Response(400, text="Bad Request"),
        httpx.Response(403, json=E2400),
    ],
)
def test_consulta_dps_outros_erros_nao_repetem(cert_files, resposta):
    p, seen = _paths(cert_files, lambda i: resposta)
    with pytest.raises(ProviderHttpClientError):
        p.find_access_key_by_dps(DPS_ID, correlation_id="c-12345678")
    assert seen == [DPS_ID]


def test_consulta_dps_erro_persistente_nos_dois_formatos_falha(cert_files):
    p, seen = _paths(cert_files, lambda i: httpx.Response(400, json=E2400))
    with pytest.raises(ProviderHttpClientError):
        p.find_access_key_by_dps(DPS_ID, correlation_id="c-12345678")
    assert len(seen) == 2  # uma repetição, nunca em laço
