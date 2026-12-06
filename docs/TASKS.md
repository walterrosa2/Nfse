# TASKS — Plano de Execução SDD — Emissor NFS-e ENTHUS

> **Atualizado em 06/10/2026 (Claude Code):** implementação concluída e testada; **homologação oficial aprovada em 06/10/2026 (NFS-e nº 1, cStat 100, produção restrita)**; `[!]` = depende de insumo externo (certificado A1, dados do cliente, VPS). Detalhes em `Walkthrough.md` e `knowledge/handoff.md`.

**Versão:** 0.1  
**Data:** 06/10/2026  
**Modo:** PLANNING_AGENT

---

## Convenções

Status:
- `[ ]` A fazer
- `[-]` Em andamento
- `[x]` Concluído
- `[!]` Bloqueado

Prioridades:
- P0 = obrigatório antes de qualquer emissão real
- P1 = essencial ao MVP
- P2 = importante, pode entrar após fluxo principal
- P3 = evolução

---

# FASE 0 — Fundação e Segurança

## T00.01 — Criar repositório/estrutura
**Prioridade:** P0

- [x] Criar estrutura conforme `ARCHITECTURE.md`.
- [x] Configurar backend FastAPI.
- [x] Configurar frontend React/TypeScript.
- [x] Configurar PostgreSQL.
- [x] Criar `docker-compose.yml`.
- [x] Criar `.env.example`.
- [x] Criar `.gitignore`.

**Critério de aceite:** `docker compose up` inicia frontend, backend e banco sem erro.

---

## T00.02 — Proteção de segredos
**Prioridade:** P0

- [x] Bloquear `*.pfx`, `*.p12`, `.env` no Git.
- [x] Definir montagem do certificado como secret/volume somente leitura.
- [x] Definir senha do PFX como secret separado.
- [x] Garantir que frontend não tenha acesso ao certificado.

**Critério de aceite:** busca no repositório não encontra PFX nem senha.

---

## T00.03 — Logging seguro
**Prioridade:** P0

- [x] Logging estruturado.
- [x] `correlation_id`.
- [x] Redação/máscara de segredos.
- [x] Separar INFO/WARNING/ERROR.

**Critério de aceite:** testes confirmam ausência de senha/PFX nos logs.

---

# FASE 1 — Banco e Autenticação

## T01.01 — Modelos de banco
**Prioridade:** P1

Criar:
- [x] users
- [x] issuer_company
- [x] clients
- [x] service_models
- [x] recurrences
- [x] pre_issues
- [x] nfse_issues
- [x] audit_events

**Critério de aceite:** migração Alembic sobe do zero.

---

## T01.02 — Constraints de integridade
**Prioridade:** P0

- [x] unique de recorrência + competência.
- [x] unique de pre_issue na emissão.
- [x] unique da chave de acesso quando existente.
- [x] FKs.
- [x] status via enum controlado.

**Critério de aceite:** banco bloqueia duplicidades testadas.

---

## T01.03 — Login
**Prioridade:** P1

- [x] Criar usuário admin.
- [x] Hash de senha.
- [x] Endpoint login.
- [x] Rota `/me`.
- [x] Middleware/dependency de autenticação.

**Critério de aceite:** usuário não autenticado não acessa clientes/emissões.

---

# FASE 2 — Dados Mestres

## T02.01 — Importador `Clientes.xlsx`
**Prioridade:** P1

- [x] Ler planilha.
- [x] Normalizar documento.
- [x] Normalizar CEP.
- [x] Separar município/UF quando possível sem adivinhação.
- [x] Tratar linha adicional da EMPRESA LAMBDA como segundo e-mail.
- [x] Marcar dados incompletos.

**Critério de aceite:** 12 registros nomeados importados; linha complementar da EMPRESA LAMBDA não cria 13º cliente.

---

## T02.02 — Inserir EMPRESA DELTA a partir dos dados de referência
**Prioridade:** P1

- [x] Cadastrar EMPRESA DELTA URBANISMO LTDA.
- [x] CNPJ 14.000.444/0001-31.
- [x] Cadastrar e-mail/endereço conforme NFS-e de referência.

**Critério de aceite:** base consolidada possui 13 clientes potenciais.

---

## T02.03 — Tela Clientes
**Prioridade:** P1

- [x] Lista.
- [x] Busca.
- [x] Criar.
- [x] Editar.
- [x] Inativar.
- [x] Badge COMPLETO/INCOMPLETO.

**Critério de aceite:** cadastro incompleto não fica apto para emissão.

---

## T02.04 — Saneamento de registros
**Prioridade:** P1

- [!] EMPRESA NI CONTABILIDADE: solicitar/confirmar UF. _(bloqueado: planilha traz 'Barretos / S'; confirmar UF com o cliente)_
- [!] EMPRESA ZETA: confirmar município e CEP estruturados. _(bloqueado: CEP extraído (38400-452); município ausente na planilha)_
- [x] EMPRESA LAMBDA: consolidar e-mails.

**Critério de aceite:** registros saneados ficam `COMPLETO`.

---

# FASE 3 — Empresa e Modelo Fiscal

## T03.01 — Emitente
**Prioridade:** P1

- [x] Tela/config da ENTHUS.
- [x] CNPJ.
- [x] endereço.
- [x] município/IBGE.
- [x] Simples Nacional.
- [x] ambiente.

**Critério de aceite:** emitente válido disponível para montagem da DPS.

---

## T03.02 — Modelo de serviço inicial
**Prioridade:** P1

Criar seed:
- [x] `Treinamento / Implantação IA`
- [x] tributação nacional `08.02.01`
- [x] NBS `1.2205.19.00`
- [x] operação tributável
- [x] ISS não retido

**Critério de aceite:** modelo pode ser selecionado em recorrência.

---

## T03.03 — Tela Modelos de Serviço
**Prioridade:** P2

- [x] listar
- [x] criar
- [x] editar
- [x] inativar

**Critério de aceite:** alteração não reescreve notas já emitidas.

---

# FASE 4 — Recorrências e Pré-emissão

## T04.01 — CRUD de recorrências
**Prioridade:** P1

- [x] cliente
- [x] modelo
- [x] valor padrão
- [x] descrição override
- [x] periodicidade mensal
- [x] início/fim
- [x] ativo

---

## T04.02 — Seeds das quatro recorrências
**Prioridade:** P1

- [x] EMPRESA ALFA — 3.000
- [x] EMPRESA BETA — 7.000
- [x] EMPRESA GAMA — 2.000
- [x] EMPRESA DELTA — 5.000

**Critério de aceite:** total sugerido de outubro = R$ 17.000,00.

---

## T04.03 — Geração mensal
**Prioridade:** P1

Entrada:
```json
{"competence":"2026-10"}
```

- [x] localizar recorrências ativas.
- [x] ignorar as já geradas.
- [x] criar pré-emissões.
- [x] status `AGUARDANDO_REVISAO`.

**Critério de aceite:** segunda execução não duplica registros.

---

## T04.04 — Tela Emissão Mensal
**Prioridade:** P1

Exibir:
- [x] cliente
- [x] competência
- [x] valor
- [x] descrição
- [x] status
- [x] origem
- [x] checkbox de seleção

Ações:
- [x] editar
- [x] validar
- [x] excluir rascunho
- [x] emitir selecionadas

---

# FASE 5 — XSD e DPS

## T05.01 — Fixar versão documental
**Prioridade:** P0

- [x] Baixar documentação oficial vigente.
- [x] Baixar XSD oficial vigente.
- [x] Registrar versão/data em `docs/NFSE_SCHEMA_VERSION.md`.
- [x] Salvar arquivos permitidos em `backend/xsd/<versao>`.

**Regra:** não implementar XML antes desta tarefa.

---

## T05.02 — Mapear DPS formalmente
**Prioridade:** P0

Criar `docs/DPS_MAPPING.md` com:
- [x] campo interno
- [x] elemento XSD
- [x] obrigatório/opcional
- [x] regra
- [x] origem do dado
- [x] exemplo

**Critério de aceite:** 100% dos campos enviados têm origem e regra explícitas.

---

## T05.03 — Serializador DPS
**Prioridade:** P0

- [x] gerar XML determinístico.
- [x] namespaces corretos.
- [x] encoding correto.
- [x] sem tags inventadas.
- [x] testes com fixtures.

---

## T05.04 — Validador XSD
**Prioridade:** P0

- [x] carregar schema.
- [x] validar XML.
- [x] traduzir erros técnicos para estrutura utilizável pela API interna.

**Critério de aceite:** fixture inválida é recusada antes de chegar à SEFIN.

---

# FASE 6 — Certificado e Integração SEFIN

## T06.01 — Serviço do certificado
**Prioridade:** P0

- [x] carregar PFX via path/secret.
- [x] ler senha via secret.
- [x] validar erro de senha.
- [x] validar certificado indisponível.
- [x] não logar segredo.

**Critério de aceite:** serviço inicia com certificado válido e falha de forma segura quando configuração é incorreta.

---

## T06.02 — Confirmar mecanismo oficial de assinatura/autenticação
**Prioridade:** P0

- [x] Revisar manual/Swagger oficial vigente.
- [x] Documentar exatamente onde o certificado é usado.
- [x] Documentar requisitos de TLS/assinatura XML.
- [x] Criar teste isolado.

**Regra:** não assumir formato por analogia com NF-e municipal.

---

## T06.03 — Adapter SEFIN
**Prioridade:** P0

- [x] `SefinNacionalProvider`.
- [x] endpoint configurável por ambiente.
- [x] timeout.
- [x] tratamento de erro HTTP.
- [x] parsing do retorno.
- [x] correlation id interno.

Endpoint confirmado para emissão:
`POST /nfse`.

---

## T06.04 — Classificação de erros
**Prioridade:** P1

Separar:
- [x] erro de validação local
- [x] rejeição fiscal
- [x] erro HTTP 4xx técnico
- [x] erro 5xx
- [x] timeout
- [x] conexão
- [x] certificado

**Critério de aceite:** cada classe gera estado/mensagem coerente.

---

# FASE 7 — Orquestração de Emissão

## T07.01 — Idempotência
**Prioridade:** P0

- [x] gerar hash.
- [x] constraint.
- [x] lock/transação.
- [x] bloquear segunda emissão.

---

## T07.02 — Máquina de estados
**Prioridade:** P0

Implementar transições permitidas:
```text
RASCUNHO -> AGUARDANDO_REVISAO -> VALIDADO -> EMITINDO
EMITINDO -> EMITIDO
EMITINDO -> REJEITADO
REJEITADO -> AGUARDANDO_REVISAO
```

**Critério de aceite:** transição inválida retorna erro de domínio.

---

## T07.03 — Fluxo de emissão unitária
**Prioridade:** P0

- [x] validar cadastro
- [x] validar estado
- [x] idempotência
- [x] gerar XML
- [x] XSD
- [x] certificado
- [x] enviar
- [x] persistir retorno
- [x] auditoria

---

## T07.04 — Emissão em lote controlado
**Prioridade:** P1

- [x] receber lista de IDs.
- [x] processar individualmente.
- [x] não abortar todas por erro em uma nota.
- [x] resumo final por item.

---

## T07.05 — Timeout e conciliação
**Prioridade:** P0

- [x] não fazer retry cego.
- [x] registrar estado inconclusivo quando necessário.
- [x] consultar/conciliar usando recursos oficiais disponíveis.
- [x] permitir ação segura de reprocessamento.

**Critério de aceite:** simulação de timeout não gera segunda emissão automática.

---

# FASE 8 — Histórico

## T08.01 — Tela Histórico
**Prioridade:** P1

Filtros:
- [x] competência
- [x] cliente
- [x] status
- [x] NFS-e
- [x] chave

---

## T08.02 — Detalhe da emissão
**Prioridade:** P1

Exibir:
- [x] cliente
- [x] valor
- [x] descrição
- [x] DPS
- [x] NFS-e
- [x] chave
- [x] datas
- [x] status
- [x] rejeição
- [x] XML disponível para usuário autenticado

---

# FASE 9 — Testes

## T09.01 — Testes unitários de domínio
**Prioridade:** P0

- [x] idempotência
- [x] estados
- [x] recorrência
- [x] regras de bloqueio

---

## T09.02 — Testes de XML/XSD
**Prioridade:** P0

- [x] XML válido
- [x] campo obrigatório ausente
- [x] formato inválido
- [x] schema incompatível

---

## T09.03 — Testes do provider com mock
**Prioridade:** P0

- [x] sucesso
- [x] rejeição
- [x] timeout
- [x] 500
- [x] erro de certificado

---

## T09.04 — Testes de API
**Prioridade:** P1

- [x] auth
- [x] cliente incompleto
- [x] geração duplicada
- [x] emissão sem validação
- [x] emissão já emitida

---

## T09.05 — Homologação oficial
**Prioridade:** P0

- [x] configurar produção restrita.
- [x] emitir DPS de teste.
- [x] validar retorno.
- [x] consultar resultado quando aplicável.
- [x] documentar evidência.

**Gate:** nenhuma emissão em produção antes desta etapa estar aprovada.

---

# FASE 10 — Deploy

## T10.01 — Docker produção
**Prioridade:** P1

- [x] healthcheck backend.
- [x] healthcheck banco.
- [x] volumes.
- [x] secrets.
- [x] restart policy.

---

## T10.02 — HTTPS / Reverse Proxy
**Prioridade:** P1

- [!] domínio/subdomínio. _(bloqueado: depende do VPS/DNS de destino)_
- [!] HTTPS. _(bloqueado: via proxy reverso existente (Traefik/Caddy/Nginx) no VPS)_
- [x] headers.
- [x] CORS.

---

## T10.03 — Backup
**Prioridade:** P1

- [x] backup PostgreSQL.
- [x] backup XML.
- [x] política de retenção.
- [x] teste de restauração.

---

# FASE 11 — Documentação

## T11.01 — README
**Prioridade:** P1

Incluir:
- [x] pré-requisitos
- [x] instalação
- [x] variáveis
- [x] Docker
- [x] homologação
- [x] produção
- [x] troubleshooting

---

## T11.02 — Manual do usuário
**Prioridade:** P2

- [x] clientes
- [x] recorrências
- [x] gerar mês
- [x] revisar
- [x] emitir
- [x] interpretar rejeição
- [x] histórico

---

# FASE 12 — Evoluções Pós-MVP

## T12.01 — Cancelamento
**Prioridade:** P3

## T12.02 — Substituição
**Prioridade:** P3

## T12.03 — Envio automático por e-mail
**Prioridade:** P3

## T12.04 — Emissão agendada sem confirmação
**Prioridade:** P3
Somente após histórico de operação estável e regras de aprovação definidas.

## T12.05 — Dashboard financeiro
**Prioridade:** P3

---

# Ordem Recomendada ao Agente

Execute nesta sequência:

```text
F0 Segurança/Fundação
   ↓
F1 Banco/Auth
   ↓
F2 Dados
   ↓
F3 Fiscal/Serviço
   ↓
F4 Recorrências
   ↓
F5 XSD/DPS
   ↓
F6 Certificado/SEFIN
   ↓
F7 Emissão
   ↓
F8 Histórico
   ↓
F9 Testes/Homologação
   ↓
F10 Deploy
   ↓
F11 Documentação
```

---

# Gate de Produção

**É proibido liberar produção se qualquer item abaixo estiver pendente:**

- [x] XSD oficial fixado/versionado.
- [x] DPS_MAPPING.md validado.
- [x] certificado protegido.
- [x] idempotência testada.
- [x] timeout/retry seguro.
- [x] homologação oficial concluída.
- [x] backup configurado.
- [x] logs sem segredos.
- [x] emissão de teste reconciliada ponta a ponta.

---

# Instrução Final para o Agente de Desenvolvimento

Use `PRD.md` como fonte de requisitos e `ARCHITECTURE.md` como fonte de decisões técnicas.  
Implemente em pequenos incrementos verificáveis.  
Não invente campos da DPS, endpoints ou regras fiscais.  
Quando houver divergência entre os documentos locais e a documentação oficial vigente da NFS-e, **pare a implementação daquela parte, registre a divergência e atualize a especificação antes de prosseguir**.
