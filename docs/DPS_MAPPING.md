# Mapeamento formal da DPS (T05.02)

**Leiaute:** DPS v1.01 (`backend/xsd/v1.01/DPS_v1.01.xsd`) · **Regras:** Anexo I SNNFSe v1.01 (09/02/2026)
**Implementação:** `backend/app/services/dps_xml_service.py` (serialização) e `dps_factory.py` (origem dos dados e validações)

Todos os elementos enviados estão listados abaixo. Nenhum outro elemento é emitido.

## Escopo fiscal suportado

O prestador é ME/EPP optante do Simples Nacional com apuração pelo SN (a ENTHUS) **ou MEI** (desde a v0.4.0). O ISSQN é tributável.
- `opSimpNac=3`, `regApTribSN=1`, `regEspTrib=0`, `tribISSQN=1`.
- **ISS não retido** (padrão): `tpRetISSQN=1`, sem `pAliq`.
- **ISS retido pelo tomador** (desde v0.3.0): definido no cadastro do **cliente**
  (`clients.issqn_withheld`). A DPS sai com `tpRetISSQN=2` e `pAliq` = alíquota do ISS na faixa do Simples
  (`issuer_company.issqn_sn_rate_percent`, LC 123/2006, art. 21, §4º).
- **MEI** (`opSimpNac=2`): veja a tabela abaixo.
- Outros cenários (retenção pelo intermediário, regime fora do SN, não optante, tomador CPF com retenção)
  continuam **bloqueados na validação** com mensagem explícita, sem envio.

### Regras oficiais da retenção pelo tomador (Anexo I v1.01, aba "RN DPS_NFS-e")

| Regra | Condição | Como o sistema atende |
|---|---|---|
| E0621 | ME/EPP + apuração pelo SN + município conveniado + `tpRetISSQN=2/3` → `pAliq` **obrigatório**, mínimo 1,8% | validação bloqueia alíquota ausente ou < 1,80% |
| E0595 | `pAliq` não pode passar de 5% | schema (422) e validação |
| E0625 | mesmo cenário sem retenção → `pAliq` **proibido** | `pAliq` só é emitido quando `tpRetISSQN≠1` (o XML recusa o contrário) |
| E0237 | `tpRetISSQN=2` exige o endereço nacional do tomador | endereço completo já é obrigatório para cadastro COMPLETO |
| E0204 | `tpRetISSQN=2` exige CNPJ/CPF do tomador | sempre enviado |
| E0667 | CPF do tomador precisa estar parametrizado no município para reter | retenção com tomador CPF é bloqueada |
| E0583 / E0588 / E0580 | sem retenção para MEI, regime especial ou operação não tributável | cenários já bloqueados pelo escopo |

A SEFIN calcula os valores oficiais da NFS-e: `vBC`, `pAliqAplic`, `vISSQN = vBC × pAliqAplic` (E1289),
`vTotalRet` e `vLiq = vServ − vTotalRet`. O sistema mostra uma **projeção** antes da emissão (arredondamento meio para
cima, igual às notas 125 e 134). O DANFSe local e o e-mail usam os valores do XML oficial.

### Regras oficiais do MEI (Anexo I v1.01, aba "RN DPS_NFS-e"; conferidas em 18/11/2026)

| Regra | Condição | Como o sistema atende |
|---|---|---|
| E0160 | `opSimpNac` deve coincidir com o cadastro do Simples Nacional na `dCompet` | o usuário informa o regime correto da empresa |
| E0162 | `regApTribSN` **proibido** para MEI (`opSimpNac=2`) | o elemento é omitido, mesmo que o cadastro tenha um regime antigo |
| E0710 | `pTotTribSN` **proibido** para MEI | não é enviado |
| (sem regra) | o Anexo I não diz qual opção do `totTrib` o MEI deve usar; só proíbe `pTotTribSN` (E0710) | envia `indTotTrib=0` (não informar estimativa de tributos). **Confirmar na homologação (T064).** |
| E0600 | `pAliq` **proibido** para MEI | nunca enviado |
| E0583 | `tpRetISSQN` só pode ser 1 para MEI | cliente com "ISS retido" + emitente MEI = erro de validação; o gerador também recusa |
| E0174 | `regEspTrib` deve ser 0 para MEI | `special_tax_regime != 0` é bloqueado |
| E0676 / E0436 / E0534 | `tribFed`, `vDedRed` e `BM` proibidos para MEI | o sistema não envia esses grupos |
| E0120 / E0124 | `IM` só deve ir se houver cadastro complementar no CNC do município | `IM` é opcional: preencher somente se o município exigir |
| E1302 | a NFS-e de MEI traz só `vLiq` em `valores` | o DANFSe local e o e-mail toleram a ausência de `vBC`/`vISSQN` |

Pendências de homologação do MEI (não resolvidas pela planilha): opção do `totTrib`, tratamento da `IM` e se algum
código de serviço é recusado para MEI (Anexo XI da LC 123). A nota exemplo da empresa confirma o que o portal envia.

## Atributos e grupos

| Elemento XSD | Obr. | Origem interna | Regra / transformação | Exemplo |
|---|---|---|---|---|
| `DPS/@versao` | S | config `NFSE_LAYOUT_VERSION` | `TVerNFSe`: 1.00 ou 1.01 | `1.01` |
| `infDPS/@Id` | S | calculado | `"DPS"` + cMun(7) + tpInsc(1: CPF, 2: CNPJ) + inscrição(14) + série(5) + nDPS(15) (TSIdDPS) | `DPS31702062100000010001900000010000…01` |
| `tpAmb` | S | config `NFSE_ENV` | 1 = produção, 2 = homologação/produção restrita | `2` |
| `dhEmi` | S | relógio do servidor (America/Sao_Paulo) | AAAA-MM-DDThh:mm:ss±hh:mm, com 1 min de margem para dhEmi ≤ dhProc (E0008) | `2026-10-06T10:00:00-03:00` |
| `verAplic` | S | config `NFSE_APP_VERSION_TAG` | 1–20 caracteres | `ENTHUS-NFSE-0.1` |
| `serie` | S | `issuer_company.dps_series` | 1–49999 = aplicativo próprio (E0010) | `1` |
| `nDPS` | S | `dps_sequences` (controle próprio, RN05) | sequencial por série; checagem `GET /dps/{id}` antes do 1º uso | `87` |
| `dCompet` | S | `pre_issues.competence_date` | AAAA-MM-DD; ≤ dhEmi (E0015); dentro do mês de competência | `2026-10-06` |
| `tpEmit` | S | fixo | 1 = Prestador | `1` |
| `cLocEmi` | S | `issuer_company.ibge_code` | município conveniado (E0037) | `3170206` |

## `prest` (prestador = emitente)

| Elemento | Obr. | Origem | Regra |
|---|---|---|---|
| `CNPJ` | S | `issuer_company.cnpj` | 14 dígitos |
| `IM` | N | `issuer_company.municipal_registration` | enviado se preenchido; obrigatório se houver cadastro complementar no CNC |
| `xNome` | **não enviado** | — | proibido quando tpEmit=1 (E0121) |
| `end` | **não enviado** | — | só obrigatório quando o emitente não é o prestador (E0129) |
| `fone` | N | `issuer_company.phone` | somente dígitos, 6–20 |
| `email` | N | `issuer_company.email` | formato válido (E0148) |
| `regTrib/opSimpNac` | S | `issuer_company.simples_option` | 3 = ME/EPP |
| `regTrib/regApTribSN` | C | `issuer_company.tax_regime` | só para opSimpNac=3 (E0162) |
| `regTrib/regEspTrib` | S | `issuer_company.special_tax_regime` | 0 quando SN + regApTribSN=1 (E0175) |

## `toma` (tomador = cliente)

| Elemento | Obr. | Origem | Regra |
|---|---|---|---|
| `CNPJ` ou `CPF` | S | `clients.tax_id` | escolhido pelo tamanho; DV validado localmente |
| `xNome` | S | `clients.legal_name` | normalizado para Latin-1 (TSString), até 300 caracteres |
| `end/endNac/cMun` | S (regra interna) | `clients.ibge_code` | opcional no XSD, mas **exigido** pelo sistema desde 06/10/2026: a revisão da NFS-e nº 136 (via API) contra a nº 126 (via portal) mostrou que a nota saía sem o endereço do tomador. Logradouro, número e bairro passaram a ser obrigatórios para o cadastro ficar COMPLETO |
| `end/endNac/CEP` | C | `clients.zip_code` | 8 dígitos |
| `end/xLgr`, `nro`, `xCpl`, `xBairro` | C | `clients.street/number/complement/district` | xCpl opcional |
| `email` | N | `clients.primary_email` | |

## `serv`

| Elemento | Obr. | Origem | Regra |
|---|---|---|---|
| `locPrest/cLocPrestacao` | S | `service_models.incidence_city_ibge` ou município do emitente | IBGE válido |
| `cServ/cTribNac` | S | `service_models.national_tax_code` | 6 dígitos (08.02.01 → `080201`) |
| `cServ/cTribMun` | N | `service_models.municipal_tax_code` | 3 dígitos, se o município exigir (E0314) |
| `cServ/xDescServ` | S | `pre_issues.description` (RN08: modelo → recorrência → pré-emissão) | 1–2000, quebras de linha preservadas |
| `cServ/cNBS` | N | `service_models.nbs_code` | 9 dígitos (1.2205.19.00 → `122051900`), existente no Anexo B (E0316) |

## `valores`

| Elemento | Obr. | Origem | Regra |
|---|---|---|---|
| `vServPrest/vServ` | S | `pre_issues.amount` (RN07) | TSDec15V2, 2 casas, > 0 |
| `trib/tribMun/tribISSQN` | S | `service_models.issqn_tax_type` | 1 = operação tributável |
| `trib/tribMun/tpRetISSQN` | S | `clients.issqn_withheld` → `2`; senão `service_models.issqn_withholding_type` (só `1` é aceito) | 1 = não retido; 2 = retido pelo tomador |
| `trib/tribMun/pAliq` | C | `issuer_company.issqn_sn_rate_percent` | **só com retenção** (E0621, 1,80% a 5,00%); proibido sem retenção (E0625/E0631). TSDec1V2 (`3.06`) |
| `trib/totTrib/pTotTribSN` | S (no MVP) | `issuer_company.total_tax_sn_percent` | `indTotTrib` é proibido para ME/EPP (E0712); TSDec2V2 |

## Assinatura (`ds:Signature`, enviada sem prefixo)

| Item | Valor |
|---|---|
| Tipo | XMLDSig enveloped, irmã de `infDPS` dentro de `DPS` |
| Referência | `URI="#<Id do infDPS>"` |
| Transforms | `enveloped-signature` + C14N 1.0 (`REC-xml-c14n-20010315`) |
| Algoritmo | `NFSE_SIGNATURE_ALGORITHM`: `sha1` (padrão, RSA-SHA1/SHA1) ou `sha256` |
| KeyInfo | `X509Data/X509Certificate` do A1 do emitente (E0718) |
| Canonicalização | C14N 1.0 inclusiva calculada sobre cópia isolada do elemento (a C14N em contexto do libxml2 gera `xmlns=""` espúrio → E0714); documento enviado já em forma canônica |
| Namespace | default `xmlns="http://www.w3.org/2000/09/xmldsig#"`, sem prefixo (E1228) |

## `tribFed/piscofins` (decisão de 06/10/2026)

O campo "Descrição Contrib. Sociais - Retidas = 0 - PIS/COFINS/CSLL Não Retidos" aparece em parte das notas emitidas
pelo portal e não aparece em outras. É opcional e
informativo, e omiti-lo tem o mesmo efeito fiscal (nada retido). Por isso **não** é enviado.

## Leiaute NT 009 (produção restrita desde 20/10/2026; produção só na virada)

Com `NFSE_DPS_LAYOUT=nt009` (padrão da homologação) a DPS é a descrita acima **mais duas mudanças**, e nada mais:

| Elemento | Mudança |
|---|---|
| `infDPS/finNFSe` | **novo, obrigatório**, valor `0` (NFS-e regular), logo depois de `tpEmit` |
| `infDPS/indDest` | **novo, obrigatório** (release 2, XSD 24/11/2026), valor `0` (destinatário = tomador), logo depois de `toma` |
| `serv/cServ/xDescServ` | passa de 3º para **último** (`cTribNac`, `cTribMun`, `cNBS`, `cIntContrib`, `xDescServ`) |

No leiaute atual (`nt004`, produção) nenhum dos dois ocorre e a DPS é idêntica à da v0.3.0. O teste
`tests/unit/test_dps_layout_nt009.py` prova que a DPS `nt009` é exatamente o golden `nt004` + essas duas mudanças.
Contexto e roteiro: `docs/VIRADA_LEIAUTE_NT009.md`.

## Não implementado (fora do MVP)

Os grupos `subst`, `interm`, `comExt`, `obra`, `atvEvento`, `infoCompl`, `vDescCondIncond`, `vDedRed`, `tribFed`, `IBSCBS` e os campos `cMotivoEmisTI` e `chNFSeRej` não são enviados.
