# Task — checklist executável

Status detalhado por item: [`docs/TASKS.md`](docs/TASKS.md) (215 feitos, 12 bloqueados por insumo externo).

## Feito
- [x] F0 Fundação: estrutura, Docker Compose, `.env.example`, `.gitignore`, secrets, logging seguro com correlation_id
- [x] F1 Banco/Auth: 8 tabelas + `dps_sequences`, constraints, migração Alembic, login JWT HttpOnly, rate limit
- [x] F2 Dados mestres: importador (12 clientes exemplo + e-mail complementar consolidado), tela de Clientes com status cadastral
- [x] F3 Emitente e modelo fiscal (08.02.01 / NBS 1.2205.19.00), telas
- [x] F4 Recorrências (4 seeds, R$ 17.000), geração mensal idempotente, tela de Emissão Mensal
- [x] F5 XSD v1.01 fixado, DPS_MAPPING, serializador determinístico, validador XSD
- [x] F6 Certificado A1, assinatura XMLDSig, adapter SEFIN com mTLS, classificação de erros
- [x] F7 Idempotência (hash + UNIQUE + lock), máquina de estados, emissão unitária/lote, conciliação
- [x] F8 Histórico com filtros, detalhe, download de XML autenticado, trilha de auditoria
- [x] F9 Testes: unitários, XML/XSD, provider, API, PostgreSQL, concorrência, E2E Playwright
- [x] F10 Docker de produção (healthchecks, volumes, secrets, restart), backup + teste de restauração, CI/CD
- [x] F11 README, manual do usuário, roteiro de homologação
- [x] F12 Multi-emitente v0.4.0 (branch `feat/multi-emitente`): migração 0004, emitente por requisição, numeração/certificado/e-mail por
      empresa, MEI, seletor e cadastro de empresas, golden da DPS da ENTHUS. Plano: `.specify/memory/tasks.md`

## Pendente (depende de você)
- [x] **T09.05 Homologação oficial:** NFS-e nº 1 em produção restrita, cStat 100 (06/10/2026)
- [x] **pTotTribSN** configurado: 6,00%
- [x] Clientes exemplo saneados
- [ ] **Saneamento:** clientes pendentes de UF/município na importação
- [ ] (futuro) **T10.02 Deploy no VPS:** domínio, HTTPS no proxy reverso, `COOKIE_SECURE=true`
- [ ] Agendar `scripts/backup.sh` diariamente no servidor
- [x] Instalação de produção local criada (http://localhost:8081, iniciada por `_start.ps1`)
- [x] Inicialização unificada em `_start.ps1` (produção padrão / `-Ambiente homologacao` / `-Dev`); `_prod.ps1` removido
- [ ] Primeira emissão real (usuário): 1 nota → conferir no portal → demais
- [ ] Agendar `_start.ps1 backup -NoPause` diariamente
- [x] **v0.3.0 ISS retido pelo tomador** (09/11/2026): cliente com retenção, alíquota do ISS no Simples, `pAliq` na DPS, DANFSe e e-mail
- [x] v0.3.0 validada na HOMOLOGAÇÃO: migração 0001→0003 no PostgreSQL, cliente com ISS retido, DPS sem erros de negócio/XSD (sem emitir)
- [x] PRODUÇÃO: cliente exemplo com ISS retido (alíquota 3,06%) validado
- [x] **v0.3.1 leiaute NT 009** (19/11/2026): produção restrita rejeitava a DPS (E1235); `NFSE_DPS_LAYOUT` (homologação = novo, produção = atual), XSD de 20/10/2026, testes, `docs/VIRADA_LEIAUTE_NT009.md`
- [x] PRODUÇÃO atualizada para a v0.3.1 (19/11 07:52, backup `db-20261119-075212`, dados idênticos, leiaute nt004)
- [x] **v0.3.2 leiaute adaptativo** (19/11/2026): `auto` reenvia a mesma DPS no outro leiaute se a SEFIN rejeitar por esquema
- [x] PRODUÇÃO atualizada para a v0.3.2 (19/11 08:43, backup `db-20261119-084355`, dados idênticos, modo adaptativo ativo)
- [ ] Acompanhar a primeira nota do ciclo de dezembro (Histórico: tentativas e `Leiaute XSD`)
- [x] v0.4.0 mesclada em `main`; ensaio da migração com os dados reais (T013) e do `downgrade` OK; trava `-AceitarMigracao` no `_start.ps1`
- [x] v0.4.0 (multi-emitente) implantada na PRODUÇÃO (20/11 07:30, backup `db-20261120-073025`, migração 0004, dados idênticos)
- [ ] Conferir na tela (Ctrl+F5): Configurações só com a ENTHUS e sem seletor; Validar uma pré-emissão sem emitir
- [x] Segunda empresa (MEI) cadastrada na produção (04/12) e homologada na produção restrita (`indTotTrib=0` aceito)
- [ ] **Implantar a v0.4.1 na produção antes de 07/12/2026** (`indDest` + `GET /dps`)
- [ ] 07/12: reconferir XSD da release 3 antes da primeira emissão
- [ ] Primeira nota da MEI em produção (preencher [PREENCHER] no modelo)
- [ ] Confirmar e-mail de faturamento e ligar envio automático de clientes com ISS retido; confirmar alíquota com a contabilidade
