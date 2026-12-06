# Roteiro de homologação oficial (T09.05) — gate de produção

Objetivo: emitir uma DPS de teste no ambiente oficial de **produção restrita** (tpAmb=2), validar o retorno e
documentar as evidências. **Nenhuma emissão em produção antes deste roteiro ser aprovado.**

Notas emitidas em produção restrita não têm valor fiscal.

> **Atenção (19/11/2026):** a produção restrita já valida a DPS no leiaute novo (NT 009: `finNFSe` obrigatório e
> `xDescServ` por último em `cServ`) e rejeita o antigo com E1235. A partir da v0.3.1 a homologação usa o leiaute novo
> automaticamente (`NFSE_DPS_LAYOUT=auto`); a produção continua no antigo até a virada. Ver
> [`VIRADA_LEIAUTE_NT009.md`](VIRADA_LEIAUTE_NT009.md).

## 1. Preparação

1. Coloque o certificado A1 da ENTHUS em `secrets/nfse_cert.pfx` e a senha em `secrets/nfse_cert_password`.
   No Windows, grave o arquivo de senha sem quebra de linha final; ela é removida de qualquer forma.
2. No `.env`, confirme: `NFSE_ENV=homologacao`, `NFSE_PRODUCTION_CONFIRMED=false`.
3. Suba com o override: `docker compose -f docker-compose.yml -f docker-compose.sefin.yml up -d --build`
4. Em **Configurações**, confira:
   - Provedor: "SEFIN Nacional (API oficial, mTLS)"
   - Certificado A1: "Válido", com o CNPJ `10.000.001/0001-90` no titular (exemplo)
   - Emitente sem pendências: informe o **pTotTribSN** (percentual aproximado de tributos do Simples, conforme sua faixa) e, se o município exigir, a **inscrição municipal**

## 2. Emissão de teste

1. Em **Emissão mensal**, use a competência corrente e crie uma **pré-emissão avulsa** de valor baixo (ex.: R$ 1,00) para um cliente com cadastro completo.
2. **Validar** e depois **Emitir selecionadas**, marcando a confirmação.
3. Resultados esperados:
   - **Sucesso:** status "Emitido", com número da NFS-e e chave de 50 dígitos. Em **Histórico → Abrir**, baixe o XML da NFS-e.
   - **Rejeição:** o código e o motivo aparecem na linha. Corrija o dado indicado e repita. As rejeições mais prováveis no primeiro envio:
     | Código | Ação |
     |---|---|
     | E0714 / E0716 / E0718 | assinatura/certificado: confirme o A1 do CNPJ e teste `NFSE_SIGNATURE_ALGORITHM=sha256` |
     | E0037 | Uberlândia sem convênio ativo na data: verifique no portal |
     | E0314 / E0316 | código municipal ou NBS: ajuste o modelo de serviço |
     | E06xx (pAliq) | parametrização municipal diferente do cenário SN padrão: registre a divergência no `docs/DPS_MAPPING.md` |
     | Regra de IM | informe a inscrição municipal em Configurações |
   - **Pendente de conciliação:** clique em **Conciliar**.

## 3. Verificações obrigatórias

- [ ] NFS-e emitida em produção restrita (número e chave registrados)
- [ ] Consulta da NFS-e pela chave funcionando (botão Conciliar ou Histórico)
- [ ] Rejeição tratada sem corromper o estado (forçar, por exemplo, uma data de competência inválida)
- [ ] Tentativa de reemitir a mesma pré-emissão bloqueada (idempotência)
- [ ] `docker compose logs backend` e `audit.jsonl` sem senha nem conteúdo do PFX
- [ ] Backup executado e teste de restauração OK

## 4. Evidências

Registre em `artifacts/homologacao/AAAA-MM-DD/`: XML da DPS e da NFS-e, capturas de tela e trecho da trilha de auditoria (correlation_id).
Atualize `docs/TASKS.md` (T09.05) e `knowledge/handoff.md`.

## 5. Liberação de produção

Somente depois de todos os itens acima:
1. Use banco e volumes **separados** (outro diretório/projeto Compose) e um proxy com HTTPS.
2. `.env`: `NFSE_ENV=producao`, `NFSE_PRODUCTION_CONFIRMED=true`, `COOKIE_SECURE=true`.
3. Revise a série da DPS: o sistema usa sua própria série (padrão 1, faixa de aplicativo próprio), separada da série do Emissor Web. Assim não há conflito com as DPS 87–91 emitidas pelo portal.

---

## Execução — 06/10/2026 (APROVADA)

| Item | Resultado |
|---|---|
| Certificado | A1 e-CNPJ ENTHUS (AC VALID RFB v5), válido até 23/02/2027; mTLS aceito (`GET /dps` → 404 autenticado) |
| DPS de teste | série 1, nº 1, EMPRESA DELTA URBANISMO LTDA, R$ 1,00, "TESTE DE HOMOLOGACAO - SEM VALOR FISCAL" |
| Tentativas 1–3 | **E0714** (erro na assinatura) — causa: C14N de subárvore do libxml2 inseria `xmlns=""` espúrio, gerando digest divergente. Corrigido em `xml_signer._c14n`; teste de regressão com libxmlsec1 (`test_assinatura_valida_no_xmlsec_regressao_e0714`) |
| Tentativa 4 | **HTTP 201**, NFS-e nº **1**, chave `31702062100000010001900000000000000126101173336561`, `cStat=100`, `tpAmb=2`, `dhProc=2026-10-06T13:52:36-03:00` |
| Rejeição sem corromper estado | 3 rejeições E0714 → REJEITADO → corrigido → reenviado com o **mesmo** nº DPS → EMITIDO |
| Consulta oficial | `GET /dps/{id}` e `GET /nfse/{chave}` retornam a mesma chave/nota; conferência DPS/tomador/valor OK |
| Idempotência | reemissão bloqueada (RN02) |
| Segredos em logs | 0 ocorrências da senha/PEM em stdout, `app.log` e `audit.jsonl` |
| Evidências | `artifacts/homologacao/2026-10-06/` (DPS, NFS-e, trilha de auditoria) — fora do Git (dados fiscais) |

## Liberação de produção — 06/10/2026 (local)

- Instalação separada `nfse-enthus-prod` (porta 8081, `.env.prod`, banco `nfse_prod`); `NFSE_ENV=producao`, `NFSE_PRODUCTION_CONFIRMED=true`.
- Cadastros copiados da homologação: 1 usuário, emitente (pTotTribSN 6,00% confirmado pela contabilidade), 1 modelo, 14 clientes, 5 recorrências (R$ 21.500,00).
  **Não copiados:** pré-emissões, notas, numeração da DPS, XML e auditoria da homologação.
- Conectividade mTLS com a SEFIN de produção verificada por consulta somente leitura (`GET /dps` → 404, série 1 livre).
- Backups: `backups/homologacao/` (final) e `backups/producao/`.
- Primeira emissão real: a cargo do usuário. Emitir **uma** nota e conferir no portal antes de emitir as demais.
