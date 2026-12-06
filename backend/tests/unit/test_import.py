"""T02.01 — importador da planilha de clientes (fixture espelha a estrutura do Clientes.xlsx)."""

import io

from openpyxl import Workbook

from app.models import Client
from app.services import seed_service
from app.services.import_service import import_clients as _import_clients
from app.services.import_service import parse_address, parse_city, split_emails

HEADER = ["RAZAO SOCIAL", "CNPJ", "ENDEREÇO", "MUNICIPIO", "CEP", "E-MAIL FINANCEIRO", "RESPONSÁVEL DO CLIENTE"]
ROWS = [
    [
        "EMPRESA ALFA CONSTRUCOES LTDA",
        "11.000.111/0001-14",
        "AVENIDA CENTRAL 100",
        "Uberlândia - MG",
        38400058,
        "financeiro@alfa.example e contato@alfa.example",
        "Contato A ",
    ],
    [
        "FUNDACAO IOTA EXEMPLO",
        "19.000.999/0001-05",
        "RUA UNIVERSITARIA, 800, CAMPUS",
        "Uberlândia - MG",
        "38405-323",
        "contabilidade@iota.example",
        "Email ",
    ],
    [
        "EMPRESA BETA CONSULTORIA LTDA",
        "12.000.222/0001-93",
        "RUA DAS FLORES, 200, SALA 10, CENTRO",
        "Uberaba - MG",
        "38045-370",
        "financeiro@beta.example",
        "Contato B ",
    ],
    [
        "KAPA",
        "21.000.111/0001-78",
        "RUA DOS PINHEIROS, 10, ANDAR 6 SALA 12 D, JARDIM",
        "Uberlândia - MG",
        "38411-159",
        "financeiro@kapa.example",
        "R",
    ],
    [
        "ETA",
        "17.000.777/0001-59",
        "AV SEGUNDA AVENIDA S/N QUADRA 1 LOTE 1",
        "APARECIDA DE GOIÂNIA",
        "74.934-605",
        "nf@eta.example",
        "Email ",
    ],
    [
        "EMPRESA GAMA AUDITORIA LTDA",
        "13.000.333/0001-62",
        "AVENIDA PAULISTA 300",
        "SAO PAULO | SP",
        "04603-905",
        "financeiro@gama.example",
        "Contato C",
    ],
    [
        "EMPRESA LAMBDA TECNOLOGIA LTDA",
        "22.000.222/0001-47",
        "Avenida Rondon Pacheco, 345 - Tabajaras",
        "Uberlândia - MG,",
        "38.400-242",
        "contato@lambda.example",
        "Contato D ",
    ],
    [None, None, None, None, None, "pagamentos@lambda.example", None],
    [
        "EMPRESA MI CONTABILIDADE LTDA",
        "23.000.333/0001-16",
        "R Marechal Deodoro  1040  Sala 203",
        "Concordia - SC",
        "89.700-055",
        "financeiro@mi.example",
        "Contato E",
    ],
    [
        "EMPRESA NI CONTABILIDADE LTDA",
        "24.000.444/0001-95",
        "Avenida 17, 1096 Centro",
        "Barretos / S",
        "14780-290",
        "contato@ni.example",
        "Contato F",
    ],
    [
        "FUNDACAO XI EXEMPLO",
        "25.000.555/0001-64",
        "RUA EXEMPLO Z39522, 999, CENTRO",
        "Florianópolis - SC",
        "88040-001",
        "faturamento@xi.example",
        "Contato G",
    ],
    [
        "PESSOA FISICA EXEMPLO",
        "123.456.789-09",
        "RODOVIA EXEMPLO, KM 10, ZONA RURAL",
        "Presidente Olegario - MG",
        "38750-000",
        "contato@pf-exemplo.example",
        None,
    ],
    [
        "ZETA",
        "16.000.666/0001-80",
        "Av. Brasil, 600, CEP 38.400-452",
        None,
        None,
        "financeiro@zeta.example",
        None,
    ],
]


def import_clients(db, content):
    """Importa para o emitente padrão (ENTHUS), como a CLI faz."""
    return _import_clients(db, content, issuer=seed_service.ensure_default_issuer(db))


def workbook_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(HEADER)
    for r in ROWS:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_importa_12_clientes_e_consolida_email_complementar(db):
    rep = import_clients(db, workbook_bytes())
    assert rep.created == 12 and not rep.errors
    assert db.query(Client).count() == 12  # linha complementar não cria 13º cliente
    lam = db.query(Client).filter_by(tax_id="22000222000147").one()
    assert lam.primary_email == "contato@lambda.example"
    assert lam.extra_emails_json == ["pagamentos@lambda.example"]
    assert lam.district == "Tabajaras" and lam.ibge_code == "3170206"


def test_sem_adivinhacao_registros_pendentes_ficam_incompletos(db):
    import_clients(db, workbook_bytes())
    barretos = db.query(Client).filter_by(tax_id="24000444000195").one()
    assert barretos.uf is None and barretos.registration_status.value == "INCOMPLETO"
    assert "uf" in barretos.missing_fields_json and "confirmar UF" in barretos.notes
    zeta = db.query(Client).filter_by(tax_id="16000666000180").one()
    assert zeta.zip_code == "38400452" and zeta.city is None
    assert zeta.registration_status.value == "INCOMPLETO"
    eta = db.query(Client).filter_by(tax_id="17000777000159").one()
    assert eta.uf is None and eta.number is None  # número ambíguo não é inferido
    alfa = db.query(Client).filter_by(tax_id="11000111000114").one()
    # sem bairro na planilha: incompleto (nota não pode sair sem endereço)
    assert alfa.registration_status.value == "INCOMPLETO" and alfa.missing_fields_json == ["district"]
    assert alfa.extra_emails_json == ["contato@alfa.example"]
    iota = db.query(Client).filter_by(tax_id="19000999000105").one()
    assert iota.registration_status.value == "COMPLETO" and iota.district == "CAMPUS"
    pf = db.query(Client).filter_by(tax_id="12345678909").one()
    assert pf.tax_id_type.value == "CPF" and pf.ibge_code == "3153400"


def test_reimportacao_idempotente(db):
    import_clients(db, workbook_bytes())
    rep = import_clients(db, workbook_bytes())
    assert rep.created == 0 and db.query(Client).count() == 12


def test_parsers():
    assert parse_city("SAO PAULO | SP")[:2] == ("SAO PAULO", "SP")
    assert parse_city("Barretos / S")[1] is None
    assert parse_address("Avenida 17, 1096 Centro")["district"] == "Centro"
    assert parse_address("R Marechal Deodoro 1040 Sala 203")["number"] is None
    assert split_emails("a@x.com e b@y.com") == ["a@x.com", "b@y.com"]
