# Integração SEFIN Nacional (T06.02 / T06.03 / T06.04)

Fonte: *Manual dos Contribuintes — Guia para utilização das APIs do Emissor Público Nacional* (v1.2, out/2025) e
Anexo I (RN_RECEPCAO_DPS). Código: `backend/app/integrations/sefin/`.

## Endpoints

| Ambiente | Base URL | tpAmb |
|---|---|---|
| Homologação (produção restrita) | `https://sefin.producaorestrita.nfse.gov.br/SefinNacional` | 2 |
| Produção | `https://sefin.nfse.gov.br/SefinNacional` | 1 |

As duas URLs podem ser sobrescritas por `NFSE_SEFIN_URL_HOMOLOGACAO` e `NFSE_SEFIN_URL_PRODUCAO`.
A produção exige `NFSE_ENV=producao`, `NFSE_PRODUCTION_CONFIRMED=true` e `NFSE_PROVIDER=sefin`. Sem os três, a aplicação não sobe (CA07).

| Operação | Método/rota | Uso no sistema |
|---|---|---|
| Emitir NFS-e (síncrono) | `POST /nfse` | emissão |
| Consultar NFS-e | `GET /nfse/{chaveAcesso}` | conciliação |
| Chave pela DPS | `GET /dps/{idDps}` | checagem de numeração (RN05) e conciliação após incerteza |

## Onde o certificado A1 é usado

1. **Transporte (mTLS):** toda chamada usa TLS com certificado de cliente. RN_RECEPCAO_DPS (E1200–E1209) exige ICP-Brasil, v3, uso "Autenticação Cliente" e extensão de CNPJ (OID 2.16.76.1.3.3). As URLs respondem HTTP 403 sem o certificado.
2. **Assinatura da DPS:** XMLDSig do `infDPS` com o mesmo A1 do emitente (E0714–E0718). Detalhes em `docs/DPS_MAPPING.md`.

O PFX e a senha são lidos só pelo backend (`NFSE_CERT_PATH` e `NFSE_CERT_PASSWORD_FILE`, montados como Docker secrets).
Para o mTLS, a chave é gravada em PEM num diretório temporário com permissão 0600 e apagada ao fim de cada chamada.
Nem a senha nem o conteúdo do certificado aparecem em logs ou respostas da API (teste: `tests/unit/test_certificate_and_logs.py`).

## Contrato

```
POST /nfse
{"dpsXmlGZipB64": base64(gzip(xml_dps_assinado_utf8))}

200/201 -> {"chaveAcesso": "...50 dígitos...", "nfseXmlGZipB64": "...", "idDps": "...", "alertas": [...]}
400     -> {"erros": [{"Codigo": "E0015", "Descricao": "...", "Complemento": "..."}]}
```

O parser aceita `erros` ou `erro` e nomes de campo em qualquer caixa.

## Classificação de erros e efeito no estado

| Classe | Exemplo | A SEFIN processou? | Estado da emissão | Pré-emissão | Reenvio |
|---|---|---|---|---|---|
| Validação local | XSD, cadastro incompleto | não enviado | — | AGUARDANDO_REVISAO | após correção |
| Certificado | PFX ausente, senha errada, expirado | não | FALHA_TECNICA | VALIDADO | liberado |
| Conexão | DNS, recusa, handshake TLS, timeout de conexão | não | FALHA_TECNICA | VALIDADO | liberado |
| HTTP 4xx técnico | 401, 403, 404, 415 sem `erros` | não | FALHA_TECNICA | VALIDADO | liberado |
| Rejeição fiscal | HTTP 400 com `erros` | sim (rejeitou) | REJEITADO | REJEITADO | após correção, **mesmo nº DPS** |
| Duplicidade | E0014 | sim (já existe) | PENDENTE_CONCILIACAO | EMITINDO | **bloqueado** até conciliar |
| Timeout de leitura | resposta não recebida | **incerto** | PENDENTE_CONCILIACAO | EMITINDO | **bloqueado** até conciliar |
| HTTP 5xx | 500, 502, 503 | **incerto** | PENDENTE_CONCILIACAO | EMITINDO | **bloqueado** até conciliar |
| Resposta ilegível | 201 sem chave | **incerto** | PENDENTE_CONCILIACAO | EMITINDO | **bloqueado** até conciliar |

## Conciliação (T07.05)

`POST /api/issues/reconcile/{pre_issue_id}` consulta `GET /dps/{id}`:
- **Chave encontrada:** `GET /nfse/{chave}`. Em seguida confere o Id da DPS, o documento do tomador e o valor. Se tudo bater, grava a nota como EMITIDO. Se não bater, marca `LOCAL_CONFLITO_DPS` e aloca um novo número no próximo envio.
- **404:** está comprovado que a DPS não gerou NFS-e. A emissão vira FALHA_TECNICA e a pré-emissão volta para VALIDADO. O reenvio usa o **mesmo** número de DPS. Se a nota tiver sido gerada mais tarde, a SEFIN responde E0014 e o caso volta para a conciliação.

Não existe retry automático em nenhum ponto. Toda nova tentativa de envio exige uma ação explícita do usuário.
