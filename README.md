# Emissor NFS-e ENTHUS

Aplicação web para preparar, revisar e emitir todo mês as NFS-e da **ENTHUS CONSULTORIA LTDA** pela API oficial
do **Emissor Público Nacional (SEFIN Nacional)**, substituindo o preenchimento manual no portal.

Fluxo: recorrências → pré-emissões da competência → revisão (valor, descrição, data) → validação (regras + XSD
oficial) → **confirmação humana** → DPS assinada com o A1 → `POST /nfse` → NFS-e armazenada (XML, número, chave) → histórico.

| Camada | Tecnologia |
|---|---|
| Frontend | React 18 + TypeScript + Vite + TanStack Query (servido por Nginx) |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, lxml, cryptography, httpx |
| Banco | PostgreSQL 16 (SQLite para desenvolvimento e testes rápidos) |
| Infra | Docker Compose; certificado A1 via Docker secrets |

Documentação: [`docs/`](docs/), com [PRD](docs/PRD.md), [Arquitetura](docs/ARCHITECTURE.md), [Tarefas](docs/TASKS.md),
[Mapeamento DPS](docs/DPS_MAPPING.md), [Versão do XSD](docs/NFSE_SCHEMA_VERSION.md), [Integração SEFIN](docs/INTEGRACAO_SEFIN.md),
[Homologação oficial](docs/HOMOLOGACAO.md) e [Manual do usuário](docs/MANUAL_USUARIO.md).

---

## Pré-requisitos

- Docker Desktop / Docker Engine 24+ com Compose v2
- Para desenvolvimento sem Docker: Python 3.12 (`py -3.12`) e Node.js 22
- Para emissão real: certificado **A1 (PFX) ICP-Brasil** da ENTHUS e a senha

## Execução com Docker (recomendado)

```bash
cp .env.example .env            # edite senhas, APP_SECRET_KEY, ADMIN_EMAIL/ADMIN_PASSWORD
docker compose up -d --build    # http://localhost:8080
```

No primeiro start o backend executa, nesta ordem e de forma idempotente:
1. `alembic upgrade head`
2. criação do usuário admin (`ADMIN_EMAIL`/`ADMIN_PASSWORD`, mínimo de 10 caracteres)
3. importação de `Dados/Clientes.xlsx`, se existir (montado em modo somente leitura)
4. seeds: emitente ENTHUS, modelo "Treinamento / Implantação IA" (08.02.01 / NBS 1.2205.19.00), clientes exemplo
   e as recorrências de referência

Por padrão a stack sobe em **homologação com provedor simulado** (`NFSE_PROVIDER=mock`), que não emite nenhuma nota real.

### Integração real (homologação oficial com o A1)

```bash
# coloque os arquivos (nunca versionados):
#   secrets/nfse_cert.pfx
#   secrets/nfse_cert_password   (somente a senha)
docker compose -f docker-compose.yml -f docker-compose.sefin.yml up -d --build
```

Siga o roteiro em [`docs/HOMOLOGACAO.md`](docs/HOMOLOGACAO.md).

### Produção local (em uso desde 06/10/2026)

Instalação **separada** da homologação: projeto Docker `nfse-enthus-prod`, banco `nfse_prod`, volumes próprios,
configuração em `.env.prod` (fora do Git), porta **8081** e cookie de sessão próprio.

**`_start.ps1` é o ÚNICO script de inicialização** (o `_start.bat` só repassa para ele; sem argumentos, sobe a produção).

```powershell
.\_start.ps1                          # PRODUÇÃO: http://localhost:8081 (notas com valor fiscal)
.\_start.ps1 status | logs | stop     # da produção
.\_start.ps1 backup                   # backups/producao/ (rode diariamente pelo Agendador de Tarefas)
.\_start.ps1 atualizar                # nova versão: backup + rebuild com o código atual + migrações + health
.\_start.ps1 atualizar -AceitarMigracao  # produção: só quando o código tem migração de banco mais nova (a trava aborta sem isso)
.\_start.ps1 -Ambiente homologacao    # HOMOLOGAÇÃO: http://localhost:8080 (produção restrita, sem valor fiscal)
.\_start.ps1 status -Ambiente homologacao
```

No `start`, o script liga o Docker Desktop se o engine não responder, sobe a stack e só considera que deu certo quando
o `/api/health` confirma o ambiente (`nfse_env`). Depois abre o navegador (`-NoBrowser` para não abrir). Se der erro,
a janela fica aberta com a causa (`-NoPause` para não segurar) e o registro fica em `logs/start.log`.

### Mais de uma empresa (multi-emitente, v0.4.0)

O emissor atende mais de uma empresa. Cadastre em **Configurações → Empresas emitentes** e coloque o certificado A1 de
cada empresa em `secrets/emitentes/<CNPJ>/` (`cert.pfx` + `password`; veja `secrets/README.md`). A ENTHUS não muda:
continua com `secrets/nfse_cert.pfx`. O seletor de empresa aparece com 2 ou mais empresas ativas. Empresa MEI é suportada.
Para atualizar a produção e, se preciso, voltar: [`docs/IMPLANTACAO_V040.md`](docs/IMPLANTACAO_V040.md).

### Produção em servidor (futuro)

A produção só é liberada depois que a homologação oficial for aprovada (veja o *Gate de Produção* em `docs/TASKS.md`).
No `.env`: `NFSE_ENV=producao`, `NFSE_PRODUCTION_CONFIRMED=true`, `COOKIE_SECURE=true`, e o sistema precisa estar atrás de
um proxy reverso com HTTPS (Traefik, Caddy ou Nginx) apontando para a porta `HTTP_PORT`. Use banco e segredos
**separados** dos de homologação.

## Execução local (desenvolvimento)

```powershell
.\_start.ps1 -Dev     # ou: _start.bat -Dev
```

O modo `-Dev` cria a venv, instala as dependências, gera `backend/.env` (SQLite **de teste**, com admin próprio),
aplica as migrações, faz o bootstrap e abre:
- backend: http://127.0.0.1:8007/api/docs (uvicorn `--reload`)
- frontend: http://127.0.0.1:5180 (Vite, com proxy de `/api` para a 8007)

As portas padrão de desenvolvimento são 8007 (API) e 5180 (Vite). Se alguma estiver ocupada, o script para e informa qual processo
está usando a porta (para trocar, use `-DevApiPort` / `-DevWebPort`). Ele também confere que o proxy do Vite chega a
esta API, para o login não ir parar em outra aplicação. **Não use `-Dev` para emitir notas**: os dados são de teste.

## Variáveis de ambiente

| Variável | Padrão | Descrição |
|---|---|---|
| `APP_SECRET_KEY` | — | chave dos tokens JWT (obrigatória em prod) |
| `DATABASE_URL` | sqlite local | `postgresql+psycopg://...` no Docker |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | — | usuário criado se a base não tiver nenhum |
| `CORS_ORIGINS` | `http://localhost:5173` | origens permitidas (separadas por vírgula) |
| `COOKIE_SECURE` | `false` | `true` atrás de HTTPS |
| `NFSE_ENV` | `homologacao` | `homologacao` (tpAmb=2) ou `producao` (tpAmb=1) |
| `NFSE_PRODUCTION_CONFIRMED` | `false` | gate obrigatório para produção |
| `NFSE_PROVIDER` | `mock` | `mock` (simulado) ou `sefin` (API oficial) |
| `NFSE_DPS_LAYOUT` | `auto` | leiaute da DPS: `auto` (adaptativo: começa em `nt009` na homologação e `nt004` na produção e acompanha a SEFIN), `nt004` ou `nt009` (fixos); ver `docs/VIRADA_LEIAUTE_NT009.md` |
| `NFSE_CERT_PATH` / `NFSE_CERT_PASSWORD_FILE` | — | PFX e arquivo de senha (secrets) |
| `NFSE_SIGNATURE_ALGORITHM` | `sha1` | `sha1` ou `sha256` |
| `NFSE_CERTS_DIR` | `/run/nfse-certs` | pasta dos certificados das demais empresas (`<CNPJ>/cert.pfx` + `password`) |
| `NFSE_CERT_CNPJ_GUARD` | `block` | `block`, `warn` ou `off`: CNPJ do certificado x CNPJ da empresa (só pasta por empresa) |
| `NFSE_HTTP_TIMEOUT` | `30` | timeout de leitura (s) |

## Testes e qualidade

```bash
cd backend
.venv/Scripts/python -m pytest --cov                    # SQLite (98 testes)
TEST_DATABASE_URL=postgresql+psycopg://... pytest       # PostgreSQL (+ teste de concorrência)
.venv/Scripts/ruff check app tests

cd frontend
npm run typecheck && npm test && npm run build
E2E_EMAIL=... E2E_PASSWORD=... npx playwright test      # UI contra a stack em http://localhost:8080 (banco limpo)

py -3 scripts/smoke_e2e.py --email ... --password ...   # smoke via API
```

## Operação

- **Backup:** `scripts/backup.sh` (pg_dump + XML, retenção de 90 dias). **Teste de restauração:** `scripts/restore_test.sh backups/db-*.dump`, que restaura em um banco temporário e compara contagens. Agende o backup diário (cron/Task Scheduler).
- **Logs:** stdout do container e `/var/log/nfse/app.log`; trilha de auditoria em `/var/log/nfse/audit.jsonl` e na tabela `audit_events` (visível no detalhe de cada emissão). Senhas, tokens e PEM são mascarados.
- **XML:** volume privado `xmldata` (`/var/lib/nfse/xml/{dps,nfse}/AAAA-MM/`), baixado somente por usuário autenticado.

## Solução de problemas

| Sintoma | Causa provável / ação |
|---|---|
| Emissão bloqueada com "pTotTribSN não informado" | Configurações → informe o % aproximado de tributos do Simples |
| Cliente "Cadastro incompleto" | Clientes → Editar: e-mail, CEP e município (busca IBGE) |
| Status "Pendente de conciliação" | Envio com resultado incerto: clique em **Conciliar** (nunca reenvie às cegas) |
| HTTP 403 / falha de conexão com a SEFIN | Certificado ausente/inválido para mTLS. Verifique em Configurações → Certificado A1 |
| Rejeição E0714/E0716/E0718 | Assinatura/certificado: confirme o A1 do CNPJ emitente; teste `NFSE_SIGNATURE_ALGORITHM=sha256` |
| Rejeição E0010 | Série fora de 1–49999 |
| Container backend reiniciando | `docker compose logs backend`; normalmente `.env` incompleto (APP_SECRET_KEY, POSTGRES_PASSWORD) |

## Segurança

- O PFX e a senha ficam apenas no backend (secrets montados como somente leitura). `.gitignore` bloqueia `*.pfx`, `*.p12`, `.env` e `secrets/*`.
- Login com bcrypt, JWT em cookie HttpOnly `SameSite=Strict`, rate limit de 5 falhas a cada 5 min, CORS restrito e headers de segurança/CSP no Nginx.
- `Dados/*.xlsx` (dados de clientes) não é versionado.
