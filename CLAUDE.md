# Emissor NFS-e ENTHUS — instruções do projeto

Contexto e histórico: `knowledge/handoff.md`. Documentação: `README.md` e `docs/`.

## ATENÇÃO: o que roda na produção

- **Produção (porta 8081) = v0.4.0 (multi-emitente)**, implantada em 20/11/2026 (backup `db-20261120-073025`, migração `0004`
  aplicada; dados da ENTHUS idênticos, conferidos por `scripts/conferir_migracao.py`). Hoje há **uma** empresa cadastrada (ENTHUS),
  então a tela é a de sempre e o seletor de empresa não aparece. `main` = produção.
- Volta: `alembic downgrade 0003` (só enquanto houver UMA empresa) + `git checkout v0.3.2` + `atualizar` — ver `docs/IMPLANTACAO_V040.md` §5.
  Depois que a 2ª empresa emitir, só o caminho B (restaurar backup) volta atrás.
- Trava do `_start.ps1`: `atualizar` em produção aborta se o código tiver migração de banco mais nova que o banco; só
  `-AceitarMigracao` a aplica. Não atualizar a produção no mesmo dia da virada do leiaute da DPS.

## URGENTE: v0.4.1 na produção ANTES de 07/12/2026 (virada da SEFIN)

Cronograma oficial: releases 1-3 da NT 009 em produção em **07/12/2026**. A v0.4.1 (em `main`, ainda **não implantada**) adiciona
`indDest` ao leiaute novo e o formato novo do `GET /dps/{id}` (E2400). Sem ela, as emissões falham depois da virada. Implantar:
`.\_start.ps1 atualizar` (sem migração; precisa de liberação do usuário). Release 3 sem XSD publicado: reconferir em 07/12.

## PRAZO anterior: virada do leiaute da DPS (NT 009)

A produção restrita da SEFIN já rejeita a DPS antiga (E1235); a produção real deve migrar em 01/12/2026 (anúncio, sem
cronograma formal). Desde a **v0.3.2**, `NFSE_DPS_LAYOUT=auto` (padrão, **já ativo na produção**) é adaptativo: começa no leiaute
atual e, se a SEFIN rejeitar a DPS por esquema (E1235 citando `finNFSe`/`xDescServ`), reenvia a MESMA DPS no outro leiaute e
lembra o que funcionou. **Nenhuma troca manual é obrigatória**; fixar `nt009` no `.env.prod` é opcional. Roteiro e limites:
`docs/VIRADA_LEIAUTE_NT009.md`. Nunca fixar o leiaute da produção sem confirmação oficial da SEFIN.

<!-- SPECKIT START -->
## Feature multi-emitente (v0.4.0) — EM PRODUÇÃO desde 20/11/2026

Estado: implantada com suporte multi-emitente e empresas MEI (certificado em `secrets/emitentes/<CNPJ>/`,
cliente e modelo de serviço próprios, e-mail automático desligado por padrão).
Homologada na produção restrita em 04/12 (`indTotTrib=0` aceito). **Nenhuma nota dela emitida em produção por este sistema.**
Fontes: `.specify/memory/specify.md`, `.specify/memory/plan.md`, `.specify/memory/tasks.md`.

- **Objetivo:** emitir NFS-e por mais de uma empresa na mesma aplicação, escolhendo o emitente na tela.
- **Premissa inegociável:** nada pode afetar as emissões da ENTHUS em produção (DPS idêntica byte a byte,
  numeração preservada, `.env.prod`/secrets/compose sem edição, tela igual enquanto houver um só emitente).
- **Decisões:** coluna `issuer_id` nas tabelas de negócio (migração 0004 aditiva, com backfill para a ENTHUS);
  emitente por requisição via cabeçalho `X-Issuer-Id` (ausente = emitente padrão); numeração por
  (emitente, série); certificado por emitente em `secrets/emitentes/<cnpj>/`, com o certificado atual da ENTHUS
  como legado intacto; e-mail com remetente/resposta por emitente; seletor só com 2+ emitentes.
- **Ordem:** F0 rede de segurança (golden da DPS, tag v0.3.0) → F1 migração → F2 escopo no backend →
  F3 certificado/numeração → F4 e-mail → F5 frontend → F6 homologação e produção. A segunda empresa é MEI: a fase F7 (DPS para MEI) é obrigatória e vem antes da homologação dela.
- **Travas:** tarefas 🛡 que falharem param a implementação; ensaio com backup de produção e atualização da
  produção só com liberação explícita do usuário.
<!-- SPECKIT END -->
