# secrets/

Diretório local para segredos montados como Docker secrets (somente leitura no container).
**Nada aqui é versionado** (ver `.gitignore`), exceto este README.

| Arquivo | Conteúdo |
|---|---|
| `nfse_cert.pfx` | Certificado A1 (PKCS#12) da ENTHUS CONSULTORIA LTDA |
| `nfse_cert_password` | Somente o texto da senha do PFX |

No servidor Linux: `chmod 600 secrets/*`.

## Certificados das demais empresas (multi-emitente, v0.4.0)

Cada empresa emitente além da ENTHUS usa o **seu próprio** e-CNPJ A1, em uma pasta com o CNPJ (só dígitos):

    secrets/emitentes/<CNPJ>/cert.pfx        certificado A1 da empresa
    secrets/emitentes/<CNPJ>/password        somente o texto da senha do PFX

- A ENTHUS **não precisa** dessa pasta: continua com `nfse_cert.pfx` / `nfse_cert_password` (nada mudou).
- O sistema confere se o CNPJ do certificado (OID ICP-Brasil 2.16.76.1.3.3) é o da empresa e bloqueia a emissão se
  for diferente. Se o certificado não trouxer o OID, apenas registra um aviso.
- Depois de colocar os arquivos, reinicie o backend (`.\_start.ps1 stop` e `.\_start.ps1`).
- No servidor Linux: `chmod 700 secrets/emitentes/<CNPJ>` e `chmod 600` nos arquivos; o usuário do container precisa ler.
- **Nunca** envie o PFX nem a senha por chat ou e-mail.
