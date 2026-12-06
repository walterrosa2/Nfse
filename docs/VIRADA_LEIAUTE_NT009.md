# Virada do leiaute da DPS (NT 009) — o que muda e como operar

**Registrado em 19/11/2026.** Vale para a v0.3.1 em diante; o **modo adaptativo** (sem troca manual) é da v0.3.2.
**Produção:** v0.3.1 desde 19/11/2026 (backup `db-20261119-075212`), leiaute atual. Código: `backend/app/services/dps_xml_service.py`
(`layout`), `backend/app/core/config.py` (`NFSE_DPS_LAYOUT`).

## ATUALIZAÇÃO 04/12/2026 — a produção vira em 07/12 e há duas mudanças a mais (v0.4.1)

- **Cronograma oficial** (página *Cronograma das releases da NT 009*, atualizada em 02/12): releases 1, 2 e 3 em **produção em
  07/12/2026** (não mais 01/12). A release 2 entrou na produção restrita em 24/11 (pacote `esquemas-xsd-producao-restrita-20261124.zip`,
  SHA-256 `1ca83c1a7929f6d5684c9a17700fe3d3a375e4ea12b7ccb832bfc369768902c0`).
- **`indDest` passou a ser obrigatório** na raiz da `infDPS`, depois de `toma` (`0` = o destinatário é o próprio tomador). Sem ele a
  DPS do leiaute novo é **inválida**. Corrigido na **v0.4.1**.
- **`GET /dps/{id}` mudou** (SefinNacional 1.6.0): com o prefixo `DPS` responde **E2400 "O ID da DPS deve conter 42 números"**, o que
  barraria toda emissão antes do envio. A v0.4.1 repete a consulta só com os 42 dígitos **apenas nesse erro** (a produção atual não muda).
- **Prova na produção restrita (04/12):** ENTHUS emitiu a NFS-e nº 8 e a nova empresa (MEI) a NFS-e nº 1, ambas no leiaute `nt009` com
  `indDest=0`; o MEI com `indTotTrib=0` foi aceito (confirmado também pelas 28 notas dela emitidas no portal).
- **A v0.4.1 precisa estar na produção ANTES de 07/12** (`.\_start.ps1 atualizar`, sem migração de banco). Antes de 07/12 ela não muda
  nada do que é enviado (leiaute `nt004` e consulta no formato atual).
- **Não coberto ainda:** a release 3 (série da DPS na chave da NFS-e, com código alfanumérico; grupo de representantes) entra na
  produção restrita **no mesmo dia 07/12**; o XSD dela não estava publicado em 04/12. Reconferir na manhã de 07/12.

## O que aconteceu

Em 19/11/2026, uma DPS de teste enviada à **produção restrita** (homologação oficial) foi rejeitada:

> E1235 — Falha no esquema XML do DF-e. The element 'infDPS' … has invalid child element 'cLocEmi' …
> List of possible elements expected: 'cMotivoEmisTI, finNFSe'

Causa (provada com o pacote oficial): em **20/10/2026** a SEFIN publicou para a produção restrita o pacote
`NFSe-ESQUEMAS_XSD-PRODREST-v1.01-20261020` (SHA-256 `25fdcecc651a67a216496ab10d7566631e6ed10f721e37d62c7845dadb0ea267`),
que mudou a DPS **sem mudar o namespace nem o atributo `versao="1.01"`**. Para uma DPS comum (sem IBS/CBS, sem dedução)
são duas mudanças:

| # | Mudança | Onde |
|---|---|---|
| 1 | `<finNFSe>0</finNFSe>` passa a ser **obrigatório** em `infDPS`, logo depois de `tpEmit` (e de `cMotivoEmisTI`, se houver), antes de `cLocEmi` | `infDPS` |
| 2 | `xDescServ` passa a ser o **último** elemento de `cServ` (`cTribNac`, `cTribMun`, `cNBS`, `cIntContrib`, `xDescServ`) | `serv/cServ` |

`finNFSe=0` = NFS-e regular (no XSD de 20/10/2026 é o único valor aceito). Vale para qualquer regime (ME/EPP e MEI):
o elemento é incondicional no XSD.

## E a produção (tpAmb=1)?

- **Hoje a produção real segue no leiaute antigo** (NT 004 v2.0, XSD v1.01 de 09/02/2026). Prova: as 5 NFS-e da ENTHUS
  de 09/11/2026 foram autorizadas (cStat 100) nesse leiaute, depois da publicação do XSD novo.
- A SEFIN/CGNFS-e **anunciou** (comunicados de 20/10 e 29/10/2026) que os "releases 1 a 3" da NT 009 deverão estar em
  produção em **01/12/2026**, mantendo o leiaute atual até 30/11/2026. Ainda **não há cronograma formal publicado**
  (até 18/11/2026) e nenhum texto oficial liga o `finNFSe` a essa data (é inferência, forte). Também não há prova
  oficial de convivência dos dois leiautes: como o namespace e a `versao` não mudam, é **provável** que a DPS antiga passe
  a ser rejeitada com E1235 depois da virada.
- **Consequência prática:** a emissão de dezembro (competência 11/2026) pode cair exatamente na virada.

## Como o sistema se protege (NFSE_DPS_LAYOUT)

| Valor | Efeito |
|---|---|
| `auto` (padrão) | **Adaptativo (v0.3.2).** Começa em `nt009` na homologação e em `nt004` na produção (a DPS da ENTHUS continua idêntica byte a byte à da v0.3.0); se a SEFIN rejeitar por esquema, passa para o outro (ver abaixo) |
| `nt004` | Fixa o leiaute antigo (NT 004 v2.0); **sem adaptação** |
| `nt009` | Fixa o leiaute novo (finNFSe + xDescServ por último); **sem adaptação** |

- O `.env.prod` **não precisa de nenhuma alteração** para continuar como está: sem a variável, a produção fica em `nt004`.
- Cada nota guarda o leiaute usado em `nfse_issues.xsd_version` (`v1.01` = nt004, `nt009` = novo).
- O XSD usado na validação local acompanha o leiaute (`backend/xsd/v1.01` ou `backend/xsd/v1.01-prodrest-20261020`).
- Configurações → Integração mostra o leiaute em uso; o log de inicialização também (`leiaute DPS=…`).

## Leiaute adaptativo (`auto`, v0.3.2) — como a virada passa sem ninguém trocar nada

Quando a SEFIN rejeita uma DPS com **E1235** (falha de esquema) cujo texto cita `finNFSe` ou `xDescServ`, o emissor entende
que a SEFIN espera o **outro** leiaute e:

1. reconstrói a **mesma** DPS (mesmo nDPS, mesmo Id, mesma data de emissão) no outro leiaute, valida no XSD dele e **reassina**;
2. guarda os bytes rejeitados como `<DPS Id>-<leiaute>-rejeitada.xml` (evidência) e grava a auditoria `issue.layout_retry`;
3. reenvia **uma única vez**. Se a SEFIN aceitar, o leiaute aceito passa a valer para as próximas notas (em memória);
   se rejeitar de novo, a rejeição é registrada como de costume e nada muda.

Por que é seguro: erro de esquema é barrado **antes** de qualquer processamento (não gera NFS-e) e a SEFIN ainda recusa
Id repetido (E0014). Só vale para E1235 com esses elementos: timeout, 5xx, E0014 e qualquer outra rejeição continuam seguindo
as regras de sempre (conciliação, sem reenvio cego). Com `NFSE_DPS_LAYOUT` fixo (`nt004`/`nt009`) nada disso acontece.

Em uma nota emitida assim: Histórico → detalhe mostra **Leiaute XSD = nt009** e 2 tentativas; o log do backend traz
`SEFIN rejeitou a DPS … por esquema (E1235); reenviando a mesma DPS no leiaute nt009` e `Leiaute da DPS ajustado
automaticamente`. O leiaute aprendido fica **só em memória**: depois de reiniciar o container, a primeira nota repete a
tentativa rejeitada + reenvio (inofensivo). Para evitar isso após a virada, fixe `NFSE_DPS_LAYOUT=nt009` (passo 4).

## Roteiro da virada (nenhuma troca manual é obrigatória com `auto`)

0. **Colocar a v0.3.2 na produção** (a v0.3.1 já está; ela tem o seletor, mas não o modo adaptativo):
   `.\_start.ps1 atualizar` na raiz do projeto (branch `main`), com `NFSE_DPS_LAYOUT` **ausente** do `.env.prod`
   (= `auto`), num momento **sem emissão em andamento** (Histórico sem notas em EMITINDO ou PENDENTE_CONCILIACAO). O
   `atualizar` faz o backup antes de reconstruir. Conferir a linha final "No ar" (`versao 0.3.2, leiaute DPS nt004`) ou
   `/api/health`.
1. **Acompanhar** (recomendado, não bloqueia nada): a coluna **PRODUÇÃO** da página *Atualizações e Implantações* e a página
   *Documentação Atual* em <https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual>. Se o XSD de
   produção publicado passar a ter `finNFSe` em `infDPS`, é a prova da virada.
2. **Antes de 01/12, baixar o pacote de produção restrita de novo** e comparar o hash (`25fdcecc…ea267`): o release 2 da
   NT 009 pode mudar a DPS além das duas mudanças cobertas aqui (ver Riscos).
3. **Primeira nota depois da virada:** confira no Histórico o que a seção anterior descreve. Se a nota for rejeitada por outro
   motivo, o detalhe mostra o código e a mensagem da SEFIN.
4. **Opcional — fixar o leiaute** após a virada (evita a tentativa extra depois de reiniciar): `NFSE_DPS_LAYOUT=nt009` no
   `.env.prod` + `.\_start.ps1 atualizar` (mesmas pré-condições do passo 0). Se existir a variável `NFSE_DPS_LAYOUT` no
   PowerShell, ela **vence** o `.env.prod` (`Remove-Item Env:NFSE_DPS_LAYOUT`). Para desfazer, remova a linha.
5. Uma DPS rejeitada por esquema (E1235) **não gera NFS-e** e a rejeição fica registrada no Histórico. Ao corrigir
   (Validar de novo) e reenviar a **mesma** pré-emissão, o sistema **reaproveita o mesmo nDPS** (tentativa 2) e não avança
   a sequência: verificado na homologação em 19/11/2026 (DPS nº 6 rejeitada e depois autorizada).

## Riscos e pendências conhecidos

- **Release 2 da NT 009** (ainda fora do XSD de 20/10): `indDest`/`dest` na raiz da DPS, `opSimpNac=4`, `cAtvSN`,
  campos de pagamento vinculado e a série da DPS no identificador da NFS-e. O XSD pode mudar de novo antes de 01/12:
  **baixar o pacote de produção restrita de novo antes da virada** e comparar o hash.
- **Regra E0855 (IBS/CBS):** o Anexo I da produção restrita lista IBS/CBS como obrigatório para competência a partir de
  01/10/2026, sem exceção textual para o Simples, mas a nota do leiaute e o Ato Conjunto RFB/CGIBS nº 7/2026 dizem que,
  para optantes do Simples, só a partir de 01/01/2027. **Na prática (teste de 19/11/2026) a DPS sem o grupo IBSCBS foi
  aceita** (ME/EPP optante do Simples, competência 11/2026). Isso deve ser reconferido para o MEI (fase F7) e em 2027.
- O modo adaptativo cobre **apenas** as duas mudanças conhecidas (`finNFSe`, `xDescServ`). Se a SEFIN publicar o release 2
  (outras mudanças na DPS), a nota pode ser rejeitada por outro motivo: aparece no Histórico com o código da SEFIN.
- A NFS-e de retorno também mudou (`vCalcDR` → `vCalcAjusteBCISSQN`, opcional): o emissor não lê esse campo.
- O domínio de `finNFSe` é só `0` no XSD de 20/10/2026 (a NT 009 prevê 0/1/2 para notas de ajuste, fora do escopo).
- **CNPJ alfanumérico** (aceito pelo XSD novo): o emissor ainda trata CNPJ só com dígitos. Vale para os CNPJ atuais
  (todos numéricos); confirmar que o CNPJ da segunda empresa é numérico antes da fase F7.
- O valor de `NFSE_DPS_LAYOUT` tolera caixa, espaços e aspas (`NT009 `), e vazio = `auto`; um valor desconhecido
  (`nt010`) faz o backend recusar a subida, de propósito.
- A validação local (XSD) usa as configurações globais do processo; DPS e XSD só divergem se alguém montar `Settings`
  diferentes na mesma execução (não acontece no fluxo normal; o teste de emissão cobre a coerência).

## Resultado do teste na produção restrita (19/11/2026, v0.4.0 + este leiaute)

| Passo | Resultado |
|---|---|
| DPS no leiaute antigo (nº 6) | **Rejeitada, E1235** (`cLocEmi` inesperado; esperado `cMotivoEmisTI, finNFSe`) |
| Mesma DPS no leiaute NT 009 (reenvio da pré-emissão, mesmo nDPS 6) | **NFS-e nº 6 emitida**, chave `31702062100000010001900000000000000626110138749224`, sem E0855 |
| XML enviado | `finNFSe=0` logo depois de `tpEmit`; `cServ` = `cTribNac`, `cNBS`, `xDescServ` |
| NFS-e de retorno | estrutura normal; `valores` só com `vLiq` (como nas notas anteriores); DPS embutida com `finNFSe` |
| PDF | gerado (o DANFSe oficial do ADN respondeu 404 **também para as notas antigas**; o PDF local de contingência cobre) |
| E-mail | pré-visualização ok (envio desligado nesse ensaio) |
