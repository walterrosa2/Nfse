# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.4.1] — 2026-12-04

### Corrigido (necessário antes da virada da SEFIN de 07/12/2026)
- Leiaute novo da DPS: `indDest=0` obrigatório depois de `toma` (NT 009 release 2, XSD de produção restrita de 24/11/2026).
- `GET /dps/{id}`: a SefinNacional 1.6.0 responde E2400 ao identificador com o prefixo `DPS`; o emissor repete a consulta só com os
  42 dígitos (apenas nesse erro). A produção atual não muda.
- Detecção adaptativa reconhece a reclamação de `indDest`; busca por chave de acesso preserva letras (release 3).
- XSD oficial de produção restrita de 24/11/2026 em `backend/xsd/v1.01-prodrest-20261124/`.

## [0.4.0] — 2026-11-20 — multi-emitente (em produção desde 20/11/2026)

Permite emitir por mais de uma empresa na mesma aplicação (ENTHUS e outras empresas, inclusive MEI). **A emissão da
ENTHUS não muda**: a DPS gerada continua idêntica byte a byte (testes de caracterização com os XMLs da v0.3.0).

### Adicionado
- **Várias empresas emitentes**: cadastro em Configurações → *Empresas emitentes* (sem exclusão, só desativação) e
  seletor de empresa no menu (aparece só com 2 ou mais empresas ativas).
- Cada empresa tem seus próprios clientes, modelos de serviço, recorrências, pré-emissões, histórico, numeração de DPS
  (por empresa e série), identidade do e-mail (nome do remetente e resposta) e certificado A1.
- **Certificado por empresa**: `secrets/emitentes/<CNPJ>/cert.pfx` + `password`. A ENTHUS segue com `NFSE_CERT_PATH`.
  Guarda de CNPJ: bloqueia certificado de outra empresa (`NFSE_CERT_CNPJ_GUARD`).
- **MEI** (`opSimpNac=2`): DPS sem `regApTribSN`, `pTotTribSN` e `pAliq`; `indTotTrib=0`; sem ISS retido (Anexo I v1.01:
  E0162, E0710, E0600, E0583, E0174). `indTotTrib=0` precisa de confirmação na homologação oficial.
- API: `X-Issuer-Id` (ausente = empresa padrão), `GET/POST /api/issuers`, `GET/PUT /api/issuers/{id}`,
  `POST /api/issuers/{id}/activate|deactivate`; `?issuer_id=` nos links de download de XML/PDF.
- Migração `0004` (aditiva e reversível; aborta sem alterar nada com 0 ou 2+ emitentes) e `scripts/conferir_migracao.py`
  (fotografia antes × depois dos dados).
- Envio automático de e-mail por empresa (empresa nova nasce desligada).
- `docs/IMPLANTACAO_V040.md`: roteiro de implantação, conferência antes × depois e as duas formas de voltar à v0.3.0.
- `scripts/conferir_migracao.py` com hash de conteúdo por tabela, comparação por empresa e testes de mutação.

### Corrigido
- Pasta de certificados ilegível (permissão) não derruba mais a API, nem para a ENTHUS.
- CNPJ e município da empresa travam assim que um número de DPS é reservado (evita nota presa).
- Cabeçalho `X-Issuer-Id` enorme/em branco; scripts administrativos respeitam a empresa padrão.

### Alterado
- Lote de emissão com pré-emissão de outra empresa é recusado inteiro antes de alocar número ou enviar.
- Numeração da DPS: criação da linha da sequência protegida contra corrida (1ª emissão de uma série).
- `app_version` 0.4.0.

## [0.3.1] — 2026-11-19 (não lançado em produção)

## [0.3.2] — 2026-11-19

### Adicionado
- **Leiaute adaptativo da DPS** (`NFSE_DPS_LAYOUT=auto`, o padrão): se a SEFIN rejeitar a DPS por esquema (E1235 citando
  `finNFSe`/`xDescServ`), o emissor reenvia a **mesma** DPS (mesmo nDPS) no outro leiaute, uma única vez, reassinada e
  validada no XSD dele, e passa a usar o leiaute aceito. A produção emite antes e depois da virada da SEFIN (prevista para
  01/12/2026) sem troca manual. Leiaute fixo (`nt004`/`nt009`) desliga a adaptação.
- Evidência: bytes rejeitados em `<DPS Id>-<leiaute>-rejeitada.xml`; auditoria `issue.layout_retry`.
- A troca só ocorre em erro de **estrutura** do esquema (`invalid child element`/`incomplete content` citando `finNFSe` ou
  `xDescServ`); erro de valor de campo não dispara. A resposta que motivou a troca fica na auditoria (`first_rejection`) e no log.
- Mock da SEFIN simula o esquema de cada leiaute (`schema_layout`); `/api/system.dps_layout_auto`.

### Alterado
- `app_version` 0.3.2.

## [0.3.1] — 2026-11-19 (em produção desde 19/11/2026)

### Adicionado
- **Leiaute NT 009 da DPS** (XSD da produção restrita de 20/10/2026): `finNFSe=0` logo depois de `tpEmit` e
  `xDescServ` como último elemento de `cServ`. A produção restrita rejeitava a DPS antiga com **E1235**.
- Variável `NFSE_DPS_LAYOUT` (`auto` | `nt004` | `nt009`). `auto`: **homologação = nt009; produção = nt004**, ou seja, a DPS
  da produção continua idêntica byte a byte à da v0.3.0 até alguém definir `NFSE_DPS_LAYOUT=nt009` (a virada).
- Pacote oficial `backend/xsd/v1.01-prodrest-20261020/` (+ ZIP de proveniência) e a validação local acompanha o leiaute.
- `/api/system` e Configurações mostram o leiaute em uso (`dps_layout`); log de inicialização idem.
- `docs/VIRADA_LEIAUTE_NT009.md`: o que mudou, o que é certo e o que é inferência, e o roteiro da virada.

### Alterado
- `nfse_issues.xsd_version` grava `nt009` nas notas emitidas no leiaute novo (`v1.01` no atual, sem mudança).
- `app_version` 0.3.1.
- `NFSE_DPS_LAYOUT` tolera caixa/espaços/aspas e vazio = `auto`. `/api/health` e a linha final do `_start.ps1` mostram o leiaute.

## [0.3.0] — 2026-11-09

### Adicionado
- **ISS retido pelo tomador**: opção por cliente (Clientes → Editar → *Tributação*) e
  *Alíquota do ISS no Simples* no emitente. A DPS sai com `tpRetISSQN=2` e `pAliq` (Anexo I v1.01: E0621, E0595,
  E0625, E0237, E0667). A validação bloqueia alíquota ausente ou fora de 1,80%–5,00% e retenção com tomador CPF.
- Emissão mensal: selo *ISS retido*, valor líquido previsto e colunas de ISS/líquido na confirmação.
- DANFSe local: BC do ISSQN, alíquota aplicada, ISSQN retido e total de retenções (do XML oficial).
- E-mail: variáveis `{valor_liquido}` e `{iss_retido}`, lidas do XML oficial da NFS-e.
- Migração `0003`.
- `_start.ps1 atualizar`: sobe a versão atual, faz backup, reconstrói as imagens, aplica as migrações e confere o
  health (`-Ambiente homologacao` para a homologação).
- Suporte a cadastro idempotente de cliente com ISS retido.

### Alterado
- Modelo de serviço com retenção diferente de "Não retido" orienta a configurar a retenção no cliente.
- `app_version` 0.3.0.
- Inicialização (itens abaixo, antes não lançados):
- Inicialização unificada em **`_start.ps1`**, que passa a ser o único script de inicialização. Sem argumentos sobe a
  PRODUÇÃO (:8081); `-Ambiente homologacao` sobe a homologação (:8080);
  `-Dev` roda o desenvolvimento local. Ações `status`, `logs`, `stop` e `backup`. O `_start.bat` só repassa para o `.ps1`.
- `start` liga o Docker Desktop se necessário, valida o `/api/health` (`nfse_env`) antes de declarar sucesso, abre o
  navegador (`-NoBrowser`), segura a janela em caso de erro (`-NoPause`) e registra em `logs/start.log`. Compatível com
  o Windows PowerShell 5.1.
- Modo dev nas portas 8007 (API) e 5180 (Vite). O script aborta se a porta estiver ocupada e confere que o proxy do Vite chega a esta API.

### Removido
- `_prod.ps1` (substituído por `_start.ps1`).

## [0.2.0] — 2026-10-06

### Adicionado
- E-mail de faturamento automático após a emissão, com PDF e XML da NFS-e (SMTP). Destinatários, Cc, assunto e
  corpo personalizáveis por cliente; modelo padrão no emitente; variáveis de modelo; prévia; envio/reenvio manual;
  histórico (`email_dispatches`); e-mail de teste. Fora de produção, redireciona tudo ao remetente.
- PDF da NFS-e: DANFSe oficial (ADN `/danfse/{chave}`, mTLS) com fallback para PDF gerado do XML oficial.
- Endereço do tomador obrigatório para cadastro COMPLETO; saneamento por NFS-e anteriores no cadastro inicial.
- Migração `0002`.

## [0.1.1] — 2026-10-06

### Corrigido
- Assinatura da DPS rejeitada pela SEFIN (E0714): a C14N de subárvore do libxml2 emitia `xmlns=""` espúrio em descendentes, divergindo do digest calculado pela SEFIN. Canonicalização refeita sobre cópia isolada e documento emitido em forma canônica; verificação independente com libxmlsec1 nos testes.

### Adicionado
- Comando `python -m app.cli reset-password <email>`.
- Homologação oficial concluída: NFS-e nº 1 emitida em produção restrita (cStat 100).

## [0.1.0] — 2026-10-06

### Adicionado
- Emissão de NFS-e via API oficial da SEFIN Nacional (`POST /nfse`) com DPS v1.01, validada contra o XSD oficial e assinada (XMLDSig enveloped, sem prefixo) com certificado A1 via mTLS.
- Pré-emissões mensais geradas por recorrência, com revisão, validação e emissão em lote somente após confirmação humana.
- Idempotência em três camadas (hash determinístico, UNIQUE no banco e lock pessimista), máquina de estados e conciliação segura após timeout/5xx/E0014, sem retry cego.
- Cadastros de clientes (importação do `Clientes.xlsx`, status COMPLETO/INCOMPLETO, municípios IBGE oficiais), modelos de serviço, recorrências e emitente.
- Histórico com filtros, detalhe, download autenticado dos XML e trilha de auditoria com correlation_id.
- Separação homologação/produção com gate explícito de produção; provedor simulado para operação sem emissão real.
- Docker Compose (PostgreSQL 16, backend, Nginx), Docker secrets para o certificado, backup e teste de restauração, CI (lint, testes SQLite/PostgreSQL, build) e publicação no GHCR por tag semver.

### Conhecido
- Escopo fiscal: ME/EPP do Simples com apuração pelo SN, ISS tributável e não retido.
