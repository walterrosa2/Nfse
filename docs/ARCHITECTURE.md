# ARCHITECTURE — Emissor NFS-e ENTHUS

**Versão:** 0.1  
**Data:** 06/10/2026  
**Modo:** ARCHITECT_AGENT

---

## 1. Arquitetura Recomendada

Aplicação web monolítica modular, suficiente para um único emitente e baixo volume mensal.

```text
Browser
  |
  v
React
  |
  v
FastAPI
  |
  +-- Auth
  +-- Clientes
  +-- Serviços
  +-- Recorrências
  +-- Pré-emissões
  +-- Emissões
  +-- XML/DPS
  +-- Adapter SEFIN
  +-- Auditoria
  |
  +--> PostgreSQL
  |
  +--> Storage privado XML
  |
  +--> Secret/Certificado A1
  |
  +--> SEFIN Nacional
```

Não adotar microserviços no MVP. O volume e a complexidade atual não justificam o custo operacional.

---

## 2. Stack

### Frontend
- React
- TypeScript
- Vite
- React Router
- biblioteca de formulário/validação a definir pelo agente, evitando dependências desnecessárias

### Backend
- Python
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic

### Banco
- PostgreSQL

### Infra
- Docker Compose
- Reverse proxy existente no ambiente VPS (Traefik/Caddy/Nginx conforme infraestrutura final)
- HTTPS obrigatório

### Testes
- pytest
- testes de API do FastAPI
- mocks do adapter SEFIN
- Playwright opcional para fluxo crítico de interface

---

## 3. Princípios de Arquitetura

1. Separar domínio fiscal da interface.
2. Isolar integração SEFIN em adapter.
3. Não hardcodar endpoints.
4. Versionar migrações do banco.
5. Versionar referência do XSD usado, mas não segredos.
6. Não versionar PFX.
7. Usar máquina de estados para emissão.
8. Garantir idempotência no banco e no serviço.
9. Tratar rejeição fiscal diferente de indisponibilidade técnica.
10. Manter rastreabilidade por `correlation_id`.

---

## 4. Estrutura de Pastas

```text
nfse-enthus/
├─ backend/
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ core/
│  │  │  ├─ config.py
│  │  │  ├─ security.py
│  │  │  ├─ logging.py
│  │  │  └─ exceptions.py
│  │  ├─ api/
│  │  │  ├─ auth.py
│  │  │  ├─ clients.py
│  │  │  ├─ service_models.py
│  │  │  ├─ recurrences.py
│  │  │  ├─ preissues.py
│  │  │  └─ invoices.py
│  │  ├─ domain/
│  │  │  ├─ enums.py
│  │  │  ├─ rules.py
│  │  │  └─ idempotency.py
│  │  ├─ models/
│  │  ├─ schemas/
│  │  ├─ repositories/
│  │  ├─ services/
│  │  │  ├─ recurrence_service.py
│  │  │  ├─ preissue_service.py
│  │  │  ├─ issue_service.py
│  │  │  ├─ dps_xml_service.py
│  │  │  ├─ xsd_validation_service.py
│  │  │  └─ certificate_service.py
│  │  ├─ integrations/
│  │  │  └─ sefin/
│  │  │     ├─ client.py
│  │  │     ├─ adapter.py
│  │  │     ├─ mapper.py
│  │  │     └─ errors.py
│  │  └─ audit/
│  ├─ alembic/
│  ├─ tests/
│  │  ├─ unit/
│  │  ├─ integration/
│  │  └─ fixtures/
│  ├─ xsd/
│  ├─ requirements.txt ou pyproject.toml
│  └─ Dockerfile
├─ frontend/
│  ├─ src/
│  │  ├─ pages/
│  │  ├─ components/
│  │  ├─ services/
│  │  ├─ hooks/
│  │  └─ types/
│  └─ Dockerfile
├─ scripts/
│  ├─ import_clients.py
│  └─ seed_reference_data.py
├─ docs/
│  ├─ PRD.md
│  ├─ ARCHITECTURE.md
│  └─ TASKS.md
├─ docker-compose.yml
├─ .env.example
├─ .gitignore
└─ README.md
```

---

## 5. Modelo de Dados Proposto

### `users`
- id
- email
- password_hash
- is_active
- created_at

### `issuer_company`
- id
- legal_name
- cnpj
- city
- uf
- ibge_code
- zip_code
- address
- email
- phone
- simples_option
- tax_regime
- certificate_path_ref
- environment
- created_at
- updated_at

### `clients`
- id
- legal_name
- tax_id
- tax_id_type
- address
- city
- uf
- ibge_code
- zip_code
- primary_email
- extra_emails_json
- contact_name
- registration_status
- is_active
- created_at
- updated_at

### `service_models`
- id
- name
- national_tax_code
- nbs_code
- default_description
- issqn_tax_type
- issqn_withholding_type
- incidence_city_ibge
- is_active

### `recurrences`
- id
- client_id
- service_model_id
- frequency
- default_amount
- description_override
- suggested_issue_day
- start_date
- end_date
- is_active

### `pre_issues`
- id
- recurrence_id nullable
- client_id
- competence_month
- competence_date
- amount
- description
- source
- status
- idempotency_key
- validation_errors_json
- created_at
- updated_at

Constraint recomendada:
- unique `(recurrence_id, competence_month)` quando `recurrence_id` não for nulo.

### `nfse_issues`
- id
- pre_issue_id
- dps_number
- dps_series
- nfse_number
- access_key
- issued_at
- status
- rejection_code
- rejection_message
- dps_xml_storage_ref
- nfse_xml_storage_ref
- external_request_id
- created_at
- updated_at

Constraint recomendada:
- unique `pre_issue_id`
- unique `access_key` quando preenchida.

### `audit_events`
- id
- user_id
- correlation_id
- event_type
- entity_type
- entity_id
- result
- metadata_json
- created_at

---

## 6. API Interna Proposta

Os nomes abaixo pertencem **à nossa aplicação**, não à API oficial.

### Auth
- `POST /api/auth/login`
- `GET /api/auth/me`

### Clientes
- `GET /api/clients`
- `POST /api/clients`
- `GET /api/clients/{id}`
- `PUT /api/clients/{id}`
- `POST /api/clients/import`

### Modelos
- `GET /api/service-models`
- `POST /api/service-models`
- `PUT /api/service-models/{id}`

### Recorrências
- `GET /api/recurrences`
- `POST /api/recurrences`
- `PUT /api/recurrences/{id}`

### Pré-emissões
- `POST /api/pre-issues/generate`
- `GET /api/pre-issues?competence=2026-10`
- `PUT /api/pre-issues/{id}`
- `POST /api/pre-issues/{id}/validate`

### Emissão
- `POST /api/issues`
  - recebe lista de `pre_issue_ids`
  - processa individualmente
  - retorna sucesso/erro por item
- `GET /api/issues`
- `GET /api/issues/{id}`

---

## 7. Integração SEFIN

### Adapter
Criar interface interna:

```python
class NfseProvider:
    def issue(self, dps_xml: bytes) -> IssueResult: ...
    def get_by_access_key(self, access_key: str) -> NfseResult: ...
```

Implementação concreta:
`SefinNacionalProvider`

Isso permite:
- mock nos testes;
- troca futura;
- isolamento de mudanças do governo.

### Endpoint externo confirmado
- `POST /nfse` — recepção de DPS e geração síncrona da NFS-e.

Não inventar contratos adicionais. O agente deve conferir o Swagger/manual oficial vigente antes de implementar o payload exato.

---

## 8. Pipeline de Emissão

```text
1. carregar pre_issue VALIDADO
2. adquirir lock lógico
3. verificar idempotência
4. montar domínio DPS
5. serializar XML
6. validar XSD
7. preparar assinatura/certificado conforme especificação oficial
8. enviar ao provider
9. interpretar resposta
10a. sucesso:
    - armazenar XML NFS-e
    - persistir chave/número
    - status EMITIDO
10b. rejeição fiscal:
    - persistir código/motivo
    - status REJEITADO
10c. falha técnica/timeout:
    - não repetir cegamente
    - marcar estado técnico
    - consultar/conciliar antes de nova tentativa, quando aplicável
11. auditoria
```

### Atenção crítica
Timeout depois do envio pode criar incerteza: a SEFIN pode ter processado a DPS sem a aplicação receber resposta. Portanto retry automático cego é proibido. Antes de reenviar, deve haver estratégia de conciliação.

---

## 9. Idempotência

Gerar `idempotency_key` determinística, por exemplo:

```text
SHA256(
  issuer_cnpj +
  recurrence_id +
  competence_month
)
```

Além disso:
- constraint única no banco;
- lock/transação na emissão;
- checagem de emissão existente;
- nunca usar apenas o botão desabilitado no frontend como proteção.

---

## 10. Certificado A1

### Regras
- PFX montado como secret/volume somente leitura.
- Senha em secret separado.
- backend possui acesso; frontend não.
- `.gitignore` deve bloquear `*.pfx`, `*.p12`, `.env`.
- logs nunca exibem senha nem conteúdo binário do certificado.

### Variáveis esperadas
```text
NFSE_ENV=homologacao
NFSE_CERT_PATH=/run/secrets/nfse_cert.pfx
NFSE_CERT_PASSWORD_FILE=/run/secrets/nfse_cert_password
DATABASE_URL=...
APP_SECRET_KEY=...
```

Não guardar senha do certificado em documentação.

---

## 11. XML e XSD

Criar módulo específico para:
- mapear entidades internas -> DPS;
- serializar XML;
- validar XSD;
- armazenar versão do schema utilizada.

Diretório:
`backend/xsd/<versao>/`

### Regra
Ao iniciar a implementação:
1. obter o XSD vigente da fonte oficial;
2. registrar a versão;
3. criar fixtures XML válidas/inválidas;
4. não ajustar XML “até passar” sem rastrear a regra oficial associada.

---

## 12. Segurança

- Autenticação por sessão segura ou JWT HttpOnly, conforme decisão de implementação.
- Rate limit no login.
- CORS restrito.
- HTTPS em produção.
- SQL parametrizado via ORM.
- validação Pydantic.
- segredos fora do Git.
- backups do PostgreSQL.
- XML armazenado em diretório privado, nunca público.
- downloads de XML somente após autenticação.
- mascarar CPF/CNPJ em logs quando não necessário.

---

## 13. Deploy

### Docker Compose
Serviços mínimos:
- `frontend`
- `backend`
- `postgres`

Proxy reverso existente aponta domínio/subdomínio para frontend/backend.

### Persistência
- volume PostgreSQL
- volume privado para XML
- volume/secret do certificado

### Ambientes
- desenvolvimento local
- homologação
- produção

Produção não deve compartilhar banco nem segredos com homologação.

---

## 14. Seeds Iniciais

### Modelo de serviço
`Treinamento / Implantação IA`

### Recorrências sugeridas para primeira homologação funcional
- EMPRESA ALFA — R$ 3.000
- EMPRESA BETA — R$ 7.000
- EMPRESA GAMA — R$ 2.000
- EMPRESA DELTA — R$ 5.000

Criar inicialmente como dados revisáveis, não emitir automaticamente.

---

## 15. Riscos Técnicos

### Alto
Mudança/versão do layout oficial DPS/XSD.

Mitigação:
- adapter isolado;
- XSD versionado;
- testes de contrato.

### Alto
Retry após timeout gerar duplicidade.

Mitigação:
- idempotência;
- conciliação;
- bloqueio de retry cego.

### Alto
Vazamento do A1/senha.

Mitigação:
- secrets;
- backend-only;
- `.gitignore`;
- revisão de logs.

### Médio
Cadastro incompleto dos tomadores.

Mitigação:
- status cadastral;
- bloqueio prévio.

### Médio
Regra fiscal variar por cliente/serviço.

Mitigação:
- modelo de serviço configurável;
- não hardcodar como regra global.

---

## 16. Decisões Técnicas

- **PostgreSQL em vez de SQLite:** maior robustez para transações/locks e deploy permanente.
- **Monólito modular:** menor complexidade operacional.
- **React + FastAPI:** stack coerente com o ambiente de desenvolvimento previsto.
- **Integração sem LLM:** emissão fiscal exige comportamento determinístico.
- **Confirmação humana no MVP:** reduz risco operacional.
- **API oficial, não browser automation:** maior robustez e rastreabilidade.

## 17. Multi-emitente (v0.4.0)

- **Dados:** `issuer_id` (FK) em `clients`, `service_models`, `recurrences`, `pre_issues`, `nfse_issues` e
  `dps_sequences`; opcional em `audit_events`. Unicidades por emitente: `(issuer_id, tax_id)`, `(issuer_id, name)`,
  `(issuer_id, dps_series, dps_number)`; PK de `dps_sequences` = `(issuer_id, series)`. `issuer_company` ganha
  `is_default` (índice único parcial: no máximo um), `is_active`, `display_name`, `email_from_name`, `email_reply_to`,
  `email_auto_enabled`. Migração `0004` aditiva e reversível.
- **Emitente por requisição:** dependência `current_issuer` (`api/deps.py`): cabeçalho `X-Issuer-Id` (ou `?issuer_id=`
  nos links de download); ausente = emitente padrão. Toda busca por id passa por `issuer_service.get_scoped` (outro
  emitente = 404). Um teste varre o código para impedir consulta sem escopo.
- **Emissão:** o emitente vem da pré-emissão (`pi.issuer_id`), nunca de "o primeiro da tabela". Lote com pré-emissão de
  outro emitente é recusado inteiro antes de alocar número. `_next_number(issuer_id, series)` trava a linha da sequência
  (`FOR UPDATE`) e cria a linha com SAVEPOINT na 1ª emissão da série.
- **Certificado:** `certificate_service.resolve_certificate_source`: pasta `NFSE_CERTS_DIR/<CNPJ>/` tem prioridade; só o
  emitente padrão usa o legado `NFSE_CERT_PATH`. Guarda de CNPJ (OID 2.16.76.1.3.3) vale só para a pasta por emitente,
  nunca para o legado da ENTHUS. O provedor SEFIN e o DANFSe oficial (ADN) usam o certificado do emitente da nota.
- **E-mail:** a conta SMTP é global; `From` (nome) e `Reply-To` vêm do emitente; envio automático exige
  `issuer.email_auto_enabled` e `client.email_auto_send`.
- **MEI:** `dps_xml_service` omite `regApTribSN`, `pTotTribSN` e `pAliq` e envia `indTotTrib=0`; `dps_factory` bloqueia
  retenção para MEI (ver `docs/DPS_MAPPING.md`).
- **Frontend:** `IssuerContext` (empresa da aba em `sessionStorage`), cabeçalho `X-Issuer-Id` em toda requisição, chaves
  de cache por empresa, `Outlet` remontado ao trocar, seletor só com 2+ empresas ativas.
- **Proteção da ENTHUS:** `tests/unit/test_dps_golden.py` + `tests/fixtures/golden/*.xml` (gravados na v0.3.0) exigem a
  DPS idêntica byte a byte.
