# Walkthrough — Emissor NFS-e ENTHUS v0.1.0

## O que foi feito

Aplicação completa, um monólito modular conforme `docs/ARCHITECTURE.md`: backend FastAPI, frontend React,
PostgreSQL e Docker Compose. A integração com a SEFIN Nacional foi construída sobre a documentação e o XSD oficiais vigentes.

## Onde está cada parte

| Requisito | Código | Teste |
|---|---|---|
| RF01/CA08 Login, rotas protegidas, rate limit | `backend/app/api/auth.py`, `api/deps.py`, `core/security.py` | `tests/integration/test_api_flow.py::test_ca08_*`, `test_login_*`, `test_rate_limit_login` |
| RF02/RF03 Emitente e certificado | `api/system.py`, `services/certificate_service.py` | `tests/unit/test_certificate_and_logs.py` |
| RF04–RF06 Clientes, importação, qualidade cadastral | `api/clients.py`, `services/import_service.py`, `services/client_service.py`, `services/ibge_service.py` | `tests/unit/test_import.py`, `test_cliente_incompleto_bloqueia_validacao` |
| RF07/RF08 Modelos e recorrências | `api/service_models.py`, `api/recurrences.py`, `services/seed_service.py` | `test_crud_cliente_modelo_recorrencia_e_manual` |
| RF09–RF12/CA01/CA02 Geração, sugestão, edição, seleção | `services/preissue_service.py`, `api/preissues.py`, `frontend/src/pages/MonthlyPage.tsx` | `test_ca01_*`, `test_ca02_*`, e2e Playwright |
| RF13/CA03/RN10 DPS + XSD | `services/dps_xml_service.py`, `services/dps_factory.py`, `services/xsd_validation_service.py`, `backend/xsd/v1.01` | `tests/unit/test_dps_xml.py`, `test_ca03_*` |
| Assinatura XMLDSig | `services/xml_signer.py` | `test_assinatura_*` |
| RF14–RF16/CA04/CA05 Envio, sucesso, rejeição | `services/issue_service.py`, `integrations/sefin/*` | `tests/unit/test_sefin_client.py`, `test_ca04_*`, `test_ca05_*` |
| RF17/RN01–RN04/CA06 Idempotência | `domain/idempotency.py`, constraints em `models/__init__.py`, `issue_service._guard_idempotency` | `test_ca05_..._ca06_*`, `test_constraint_banco_*`, `test_concurrency.py` (PostgreSQL) |
| T07.02 Máquina de estados | `domain/rules.py` | `tests/unit/test_domain.py` |
| T07.05 Timeout e conciliação | `issue_service.reconcile` | `test_t0705_*`, `test_timeout_nao_processado_*`, `test_e0014_*`, `test_http_500_*` |
| RF18 Histórico | `api/invoices.py`, `pages/HistoryPage.tsx`, `IssueDetailPage.tsx` | `test_ca05_*`, e2e |
| RF19/CA07 Ambientes | `core/config.py` | `test_ca07_*` |
| RF20/CA09/RNF02/RNF05 Logs, auditoria, correlation_id | `core/logging.py`, `audit/service.py`, `main.py` | `test_log_em_arquivo_nao_contem_senha`, `test_auditoria_registra_emissao` |
| T01.01 Migrações | `backend/alembic/versions/0001_schema_inicial.py` | `tests/integration/test_migrations.py` (inclui sincronia modelo×migração) |
| T10 Docker, backup | `docker-compose*.yml`, `*/Dockerfile`, `scripts/backup.sh`, `scripts/restore_test.sh` | executados (ver abaixo) |

## Como validar

```bash
# 1. Testes backend (SQLite)
cd backend && .venv/Scripts/python -m pytest --cov        # 98 passed, 1 skipped, 91% cobertura
# 2. Testes backend (PostgreSQL)
TEST_DATABASE_URL=postgresql+psycopg://postgres:testpw@127.0.0.1:56543/nfse_test .venv/Scripts/python -m pytest   # 99 passed
# 3. Frontend
cd frontend && npm run typecheck && npm test && npm run build   # 14 passed
# 4. Stack Docker + smoke API + E2E UI
docker compose up -d --build
py -3 scripts/smoke_e2e.py --email <ADMIN_EMAIL> --password <ADMIN_PASSWORD>
cd frontend && E2E_EMAIL=... E2E_PASSWORD=... npx playwright test   # requer banco recém-criado
# 5. Backup/restauração
bash scripts/backup.sh && bash scripts/restore_test.sh backups/db-<stamp>.dump
```

## Evidências geradas (06/10/2026)
- Backend: 98 passed + 1 skipped (SQLite) e 99 passed (PostgreSQL 16). Cobertura de 91%. Ruff sem apontamentos.
- Concorrência: 4 threads emitindo a mesma pré-emissão resultaram em 1 envio (5/5 execuções).
- Frontend: typecheck limpo, 14 testes Vitest, build de 81 kB gzip.
- Docker: migração no PostgreSQL, bootstrap com clientes exemplo e recorrências; smoke API com sucesso (emissões no mock, idempotência bloqueando).
- Playwright (Chromium): 2/2, com capturas em `artifacts/screenshots/01..08-*.png`.
- Backup + restauração: contagens idênticas (13 clientes, 4 pré-emissões, 3 emissões).

## Problemas encontrados e corrigidos durante a implementação
- O XSD oficial usa `^...$` em `TSSerieDPS`, o que torna impossível validar a série. Aplicado e documentado o PATCH-LOCAL-001.
- `load_dotenv()` sem caminho carregava o `.env` da raiz (Docker) e sobrescrevia o ambiente dos testes. O carregamento agora é restrito a `backend/.env` e desligado em `APP_ENV=test`.
- `audit_events.entity_id` com 40 caracteres truncava o Id da DPS (45) no PostgreSQL. Ampliado para 64, com teste de sincronia entre modelo e migração.
- Importação da planilha: a heurística de número de endereço foi restringida para não inferir "Sala 203" como número.
- Frontend: "R$ 7.000" era interpretado como 7,00. Corrigido o separador de milhar pt-BR.

## v0.3.0 — ISS retido pelo tomador (09/11/2026)

**Motivo:** tomadores que retêm o ISS na fonte (ISS "Retido pelo Tomador", alíquota de 3,06% e valor líquido descontado).

| O quê | Onde | Teste |
|---|---|---|
| Opção por cliente `issqn_withheld` e alíquota `issqn_sn_rate_percent` no emitente | `backend/app/models/__init__.py`, `alembic/versions/0003_retencao_iss_tomador.py`, `app/schemas/__init__.py` | `test_migrations.py`, `test_iss_retido.py::test_cadastro_*`, `test_aliquota_do_emitente_*` |
| Regras E0621/E0595/E0667 e tpRetISSQN efetivo | `app/services/dps_factory.py` (`withholding_type`, `business_errors`) | `test_sem_aliquota_*`, `test_tomador_cpf_*`, `test_modelo_de_servico_retido_*` |
| `pAliq` (TSDec1V2) logo após `tpRetISSQN`; recusa pAliq sem retenção (E0625) | `app/services/dps_xml_service.py`, `app/domain/rules.py` | `test_dps_xml.py::test_iss_retido_*`, `test_aliquota_sem_retencao_*` |
| Cálculo de vISSQN (meio para cima), conferido com as notas 125 e 134 | `app/domain/rules.py::withheld_issqn` | `test_domain.py::test_iss_retido_confere_com_notas_oficiais` |
| Projeção na pré-emissão (ISS e líquido) | `app/api/serializers.py`, `app/api/preissues.py`, `frontend/src/pages/MonthlyPage.tsx` | `test_emissao_cliente_com_iss_retido_ponta_a_ponta` |
| DANFSe local e e-mail com valores oficiais | `app/services/danfse_service.py`, `app/services/email_service.py`, mock em `app/integrations/sefin/mock.py` | `test_emissao_cliente_*`, `test_email_usa_valores_oficiais_de_retencao` |
| Telas | `frontend/src/pages/ClientsPage.tsx`, `SettingsPage.tsx`, `ServiceModelsPage.tsx`, `lib/format.ts` | `format.test.ts` (formatPercent) |

**Como validar:**

    cd backend && .venv/Scripts/python -m pytest -o addopts="" -q     # 128 passed, 1 skipped (91% cobertura)
    cd frontend && npm run typecheck && npm test && npm run build      # 16 passed

Na tela: Configurações → *Alíquota do ISS no Simples* = 3,06 → Clientes → *ISS retido pelo tomador* →
Emissão mensal → Avulsa → a linha mostra *ISS retido 3,06%* e o líquido → Validar → Emitir.

## v0.4.0 — Multi-emitente

| Requisito | Código | Teste |
|---|---|---|
| DPS da ENTHUS inalterada (CA01) | `services/dps_factory.py`, `services/dps_xml_service.py` | `tests/unit/test_dps_golden.py` (+ `tests/fixtures/golden/*.xml` da v0.3.0) |
| Migração segura e reversível (CA02, CA06) | `alembic/versions/0004_multi_emitente.py`, `scripts/conferir_migracao.py` | `tests/integration/test_migracao_0004.py` (SQLite e PostgreSQL) |
| Emitente por requisição, isolamento (CA05, CA10, CA11) | `api/deps.py`, `services/issuer_service.py`, routers | `tests/integration/test_multi_emitente.py` |
| Numeração por emitente e concorrência (CA12) | `services/issue_service.py::_next_number` | `test_multi_emitente.py`, `test_concurrency.py` (PostgreSQL) |
| Lote misto recusado (CA15) | `services/issue_service.py::_ensure_same_issuer` | `test_multi_emitente.py::test_lote_misto_*` |
| Certificado por emitente e guarda de CNPJ (CA13, CA14) | `services/certificate_service.py`, `integrations/sefin/` | `tests/unit/test_certificado_por_emitente.py` |
| E-mail por emitente (CA18) | `services/email_service.py` | `test_multi_emitente.py::test_email_*`, `test_envio_automatico_*` |
| MEI | `dps_xml_service.py`, `dps_factory.py` | `tests/unit/test_dps_mei.py`, `test_multi_emitente.py::test_empresa_mei_*` |
| Seletor, cadastro de empresas, destaques (CA09, CA16) | `frontend/src/context/IssuerContext.tsx`, `components/IssuersCard.tsx`, `IssuerFields.tsx`, `Layout.tsx` | `frontend/src/test/multi-issuer.test.tsx` |

**Como validar:** `cd backend && python -m pytest --cov` (SQLite) e com `TEST_DATABASE_URL=postgresql+psycopg://...`;
`cd frontend && npm run typecheck && npm test && npm run build`; antes de atualizar a produção, rode
`scripts/conferir_migracao.py snapshot/compare` (ver `knowledge/handoff.md`).
