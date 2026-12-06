# Versão documental e de schema adotada (T05.01)

**Registrado em:** 06/10/2026 · **Leiaute DPS:** 1.01 · **Diretório:** `backend/xsd/v1.01/`

## Fontes oficiais obtidas

Todas foram baixadas de `https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual` em 06/10/2026.

| Artefato | Versão/data | SHA-256 |
|---|---|---|
| `nfse-esquemas_xsd-v1-01-20260209.zip` (XSD oficiais) | v1.01 · 09/02/2026 | `e7935cbd9470527c6cc32984c1b2263e614183bf0139ce2733eaaed2de9a8072` |
| `anexo_i-sefin_adn-dps_nfse-snnfse-v1-01-20260209.xlsx` (leiaute e regras de negócio da DPS/NFS-e) | v1.01 · 09/02/2026 | `de5bc492959eadc8bfa7540e16939995924f2188f743648eaf84d3b31e9eeb7c` |
| `manual-contribuintes-emissor-publico-api-sistema-nacional-nfs-e-v1-2-out2025.pdf` (APIs do Emissor Público Nacional) | v1.2 · out/2025 | `ac2f36e34ff565cc36d67c5d67415c33cc09f27b2dea006e8da9bcd2ddce5581` |
| `anexo_a-municipio_ibge-paises_iso2-v1-00-snnfse-20251210.xlsx` (tabela de municípios IBGE) | v1.00 · 10/12/2025 | `238b715ab2dcc2c9e0857c44d69048e0af806b45ec8499568342de4a37f4419d` |

O ZIP oficial é mantido sem alterações em `backend/xsd/` para fins de proveniência. A tabela de municípios
foi convertida para `backend/app/data/municipios_ibge.csv` (5.570 municípios; a UF é derivada dos dois
primeiros dígitos do código IBGE, porque a planilha só traz a UF na primeira linha de cada estado).

## Schemas versionados (`backend/xsd/v1.01/`)

| Arquivo | SHA-256 |
|---|---|
| `DPS_v1.01.xsd` | `fe45e5250a48e519aba89fc6a472863b8e602ed957778fb64692804933a00d0c` |
| `tiposComplexos_v1.01.xsd` | `e8e09d525574cc224ca6d1f8d8eb0366043ab2a3aa8d0d234058e6244d60e371` |
| `tiposSimples_v1.01.xsd` (**com PATCH-LOCAL-001**) | `38fcfc6cd1e9d3fb1f0491fec3cc1eefd05ff5c3c19ff52855c12e44f2acfaf2` |
| `tiposSimples_v1.01.xsd` (original do ZIP) | `830ea116c34d7310699e34b214b7214a65f7e5d3b1f09aeaa702f7e3f4283b17` |
| `xmldsig-core-schema.xsd` | `49848f732663aecb618d72ad6130c5c3240f0a10f3a1a8544b7d48a6c726046f` |
| `NFSe_v1.01.xsd` | `af0bd2d8c50acba3d9c3f3f515426eca083b3f66e3211ce8dd48a7cf101818b8` |
| demais (`evento`, `pedRegEvento`, `CNC`, `tiposEventos`, `tiposCnc`) | ver `sha256sum backend/xsd/v1.01/*` |

## Divergência registrada — PATCH-LOCAL-001

**Arquivo:** `tiposSimples_v1.01.xsd`, linha 161, tipo `TSSerieDPS`.

| | Padrão |
|---|---|
| Oficial | `^0{0,4}\d{1,5}$` |
| Local | `0{0,4}\d{1,5}` |

**Motivo:** na sintaxe de expressões regulares do XML Schema (W3C XSD 1.0, Apêndice F), `^` e `$` **não são
âncoras**; são caracteres literais, e todo padrão já é implicitamente ancorado. Validadores que seguem a
especificação (libxml2/lxml) passam a exigir os caracteres `^` e `$` no valor, e nenhuma série real
(ex.: `1`) é aceita. A semântica pretendida (1 a 5 dígitos, até 4 zeros à esquerda) é exatamente a do
padrão local. Nenhum outro padrão do pacote usa `^`/`$` (verificado por busca).

**Impacto:** nenhum no XML enviado. A correção afeta apenas a validação local.
**Ação de manutenção:** ao trocar de versão do XSD, verificar se o defeito persiste antes de reaplicar o patch.

## Segundo pacote: produção restrita de 20/10/2026 (leiaute NT 009)

**Registrado em:** 19/11/2026 · **Diretório:** `backend/xsd/v1.01-prodrest-20261020/` · usado quando o leiaute efetivo é `nt009`

Baixado de `https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual` (página de produção restrita).
O ZIP é mantido sem alterações em `backend/xsd/nfse-esquemas_xsd-PRODREST-v1-01-20261020.zip`.

| Artefato | SHA-256 |
|---|---|
| `nfse-esquemas_xsd-PRODREST-v1-01-20261020.zip` | `25fdcecc651a67a216496ab10d7566631e6ed10f721e37d62c7845dadb0ea267` |
| `DPS_v1.01.xsd` (igual ao do pacote de 09/02/2026) | `fe45e5250a48e519aba89fc6a472863b8e602ed957778fb64692804933a00d0c` |
| `NFSe_v1.01.xsd` (igual ao do pacote de 09/02/2026) | `af0bd2d8c50acba3d9c3f3f515426eca083b3f66e3211ce8dd48a7cf101818b8` |
| `tiposComplexos_v1.01.xsd` | `4f66f7c15bd3b05b3a16cbe5fa671b90c10e4c9c74276038730be1c8c794b721` |
| `tiposSimples_v1.01.xsd` (**sem patch local**: o padrão de `TSSerieDPS` já vem corrigido) | `562e326724f85cd7c41176d35e67c542376784d4c950ec1719704d480a8af226` |
| demais (`evento`, `pedRegEvento`, `CNC`, `tiposEventos`, `tiposCnc`, `xmldsig`) | ver `sha256sum backend/xsd/v1.01-prodrest-20261020/*` |

> A verificação autoritativa é o hash do **ZIP**. Os hashes por arquivo valem para os bytes originais (CRLF); no Windows
> com `core.autocrlf=true` o checkout converte, então confira com `unzip -p <zip> <arquivo> | sha256sum`.

Diferenças estruturais em relação ao pacote de 09/02/2026 que afetam a DPS comum (sem IBS/CBS e sem dedução):
`finNFSe` obrigatório em `infDPS` (entre `cMotivoEmisTI` e `chNFSeRej`) e `xDescServ` por último em `cServ`. Outras:
`vDedRed` → `vAjusteBC`; `xNome` do tomador opcional; CNPJ alfanumérico; padrões do `Id` da DPS e da chave da NFS-e;
`vCalcDR` → `vCalcAjusteBCISSQN` na NFS-e; reorganização dos grupos IBS/CBS. Detalhes e roteiro: `docs/VIRADA_LEIAUTE_NT009.md`.

## Terceiro pacote: produção restrita de 24/11/2026 (releases 1 e 2 da NT 009) — em uso no leiaute `nt009`

**Registrado em:** 04/12/2026 · **Diretório:** `backend/xsd/v1.01-prodrest-20261124/` · ZIP: `backend/xsd/nfse-esquemas_xsd-PRODREST-v1-01-20261124.zip`

| Artefato | SHA-256 (bytes originais do ZIP) |
|---|---|
| ZIP | `1ca83c1a7929f6d5684c9a17700fe3d3a375e4ea12b7ccb832bfc369768902c0` |
| `tiposComplexos_v1.01.xsd` | `3e72f4d443dfefb6c9eb97c97719261e2c0bba7a1542193729a1799ac3abdb96` |
| `tiposSimples_v1.01.xsd` | `e20074f552b2000227adcc89492ed9485b776ea96695b693444001d70c441e0c` |

Mudança que afeta a DPS comum em relação ao pacote de 20/10: `indDest` obrigatório na raiz da `infDPS` (antes ficava no grupo
IBSCBS). O pacote de 20/10 permanece no repositório só como histórico.

## Como atualizar a versão

1. Baixar o novo ZIP e o Anexo I da página oficial.
2. Criar `backend/xsd/vX.YY/`, extrair e registrar os hashes aqui.
3. Ajustar `NFSE_XSD_VERSION` e `NFSE_LAYOUT_VERSION` (config) e revisar `docs/DPS_MAPPING.md`.
4. Rodar `pytest tests/unit/test_dps_xml.py`. Se algum teste falhar, corrigir o mapeamento citando a regra oficial; não ajustar o XML por tentativa.
