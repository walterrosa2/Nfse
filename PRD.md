# PRD — Emissor NFS-e ENTHUS (resumo executivo)

O PRD completo e vigente está em [`docs/PRD.md`](docs/PRD.md) (v0.1, 06/10/2026). Este arquivo resume os pontos
principais e registra as **decisões de implementação** tomadas sobre ele.

## Objetivo
Gerar todo mês as pré-emissões das recorrências da ENTHUS CONSULTORIA LTDA (CNPJ exemplo `10.000.001/0001-90`,
Uberlândia/MG, Simples Nacional ME/EPP), permitir revisão e emitir as NFS-e pela API oficial da SEFIN Nacional,
**sempre com confirmação humana**, guardando XML, número, chave e histórico.

## Usuários
Um perfil `ADMIN` (administrador da ENTHUS responsável pela emissão).

## Requisitos
RF01–RF20, RN01–RN10, RNF01–RNF08 e CA01–CA09 estão no PRD completo. A rastreabilidade para código e testes está em `Walkthrough.md`.

## Dados sensíveis / PII (LGPD — RNF08)
| Dado | Onde | Proteção |
|---|---|---|
| Certificado A1 + senha | `secrets/` → Docker secrets | somente backend, nunca logado/retornado, fora do Git |
| CNPJ/CPF, e-mails, endereços de tomadores | PostgreSQL | acesso autenticado; `Dados/*.xlsx` fora do Git; CPF/CNPJ mascarável em logs |
| XML de DPS/NFS-e | volume privado `xmldata` | download só autenticado, com auditoria |
| Senha do admin | `users.password_hash` | bcrypt (custo 12) |

## Decisões de implementação (registradas)
1. **XSD v1.01 (09/02/2026)** adotado, com um patch local documentado (`docs/NFSE_SCHEMA_VERSION.md`, PATCH-LOCAL-001: o padrão `^...$` de `TSSerieDPS` é inválido na sintaxe XSD).
2. **Escopo fiscal:** ME/EPP com apuração pelo SN e ISS tributável. O ISS é não retido, exceto para clientes marcados como **"ISS retido pelo tomador"** (v0.3.0): a DPS sai com `tpRetISSQN=2` e `pAliq` = alíquota do ISS na faixa do Simples, configurada no emitente (Anexo I: E0621 obriga, mín. 1,80%; E0595 limita a 5%). Outros cenários (intermediário, fora do SN, MEI, tomador CPF com retenção) são bloqueados na validação, com mensagem clara (`docs/DPS_MAPPING.md`).
3. **`pTotTribSN` obrigatório:** o Anexo I proíbe `indTotTrib` para ME/EPP (E0712). O percentual precisa ser configurado pelo usuário em Configurações e o sistema não o presume.
4. **Série própria de DPS (1, faixa de aplicativo próprio):** a série das notas do portal não é presumida (RN05). Antes do primeiro uso de cada número, o sistema consulta `GET /dps/{id}`.
5. **Estado `PENDENTE_CONCILIACAO`** (na emissão técnica) para timeout, 5xx e E0014. O reenvio fica bloqueado até a conciliação.
6. **Provedor simulado (`mock`)** como padrão, para operar e testar sem emissão real.
7. **Cliente COMPLETO** exige documento válido, e-mail, CEP, município, UF e código IBGE. O endereço detalhado é opcional, como no XSD.
8. **Sem adivinhação na importação:** UF ausente ou ambígua fica pendente de saneamento.

## Multi-emitente (v0.4.0)

**Objetivo:** emitir NFS-e por mais de uma empresa na mesma aplicação (ENTHUS e uma segunda empresa, ex.: MEI), escolhendo
a empresa na tela, **sem alterar a emissão da ENTHUS em produção**.

**Requisitos:** cada empresa tem seus clientes, modelos, recorrências, pré-emissões, histórico, numeração de DPS (por
empresa e série), certificado A1 próprio e identidade de e-mail; a empresa é indicada por requisição (`X-Issuer-Id`,
ausente = empresa padrão); o backend confere a empresa em cada registro e recusa lote que misture empresas; empresa
nova nasce com o envio automático de e-mail desligado; empresas não são excluídas.

**Limitações:** um único login enxerga todas as empresas; a conta SMTP é única (muda nome e resposta); o ambiente
(homologação/produção) é da instalação; o suporte a MEI usa `indTotTrib=0`, a confirmar na homologação oficial.

**Dados sensíveis:** PFX e senha de cada empresa ficam só em `secrets/emitentes/<CNPJ>/` (fora do Git, somente leitura
no container); nunca são logados, devolvidos pela API nem incluídos em backup do banco.

Especificação: `.specify/memory/specify.md` · plano: `.specify/memory/plan.md` · tarefas: `.specify/memory/tasks.md`.
