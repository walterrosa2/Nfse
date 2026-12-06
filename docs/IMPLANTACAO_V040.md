# Implantação e volta da v0.4.0 (multi-emitente)

Roteiro para atualizar a **produção** (projeto Docker `nfse-enthus-prod`, porta 8081) da v0.3.0 para a v0.4.0 e, se for
preciso, voltar. A premissa é **não afetar as emissões da ENTHUS**. A migração `0004` é aditiva, transacional e aborta
sem alterar nada se algo estiver fora do esperado.

> **Ensaio já feito (18/11/2026):** a atualização v0.3.0 → v0.4.0 foi ensaiada com os mesmos Dockerfiles e entrypoint em
> um projeto Docker isolado (PostgreSQL, nginx, FastAPI): dados idênticos, numeração da DPS preservada, a ENTHUS emitiu sem
> enviar `X-Issuer-Id` e uma empresa MEI emitiu em seguida. Falta o ensaio com **o seu backup real** (passo 0).

> **Implantada em 20/11/2026** (backup `db-20261120-073025`): `atualizar -AceitarMigracao`; comparação antes × depois OK (nenhuma diferença nos
> dados de negócio). Os passos abaixo ficam como referência e para o caminho de volta (§5).

## 0. Antes de tudo (sem tocar na produção)

0. A produção já deve estar na **v0.3.1** (passo 0 de `VIRADA_LEIAUTE_NT009.md`): é a base da qual esta atualização
   parte e para a qual se volta. Não atualize para a v0.4.0 no mesmo dia da virada do leiaute da DPS.

1. Restaure o backup de produção mais recente em um banco **temporário** e ensaie a migração sobre ele:
   `scripts/restore_test.sh backups/producao/db-AAAAMMDD-HHMMSS.dump` mostra se o dump é restaurável. Depois aplique a
   `0004` nesse banco temporário e compare as fotografias (passo 3). Isso prova a migração com os dados reais.
2. Faça uma nota de teste da ENTHUS na **homologação** com a v0.4.0 (certificado real, produção restrita).
3. Escolha um dia sem emissão pendente: nenhuma pré-emissão em **EMITINDO** ou **PENDENTE_CONCILIACAO**
   (Histórico → filtro "Pendentes de conciliação" vazio).

## 1. Fotografia ANTES (somente leitura)

```powershell
docker exec -i nfse-enthus-prod-backend-1 sh -c 'python - snapshot --database-url "$DATABASE_URL" --out /tmp/antes.json' < scripts\conferir_migracao.py
docker exec nfse-enthus-prod-backend-1 cat /tmp/antes.json > antes.json
```

(Git Bash: prefixe com `MSYS_NO_PATHCONV=1`.) O script não está na imagem: vai por stdin. Não grava nada no banco.

## 2. Atualizar

```powershell
git checkout main   # com a v0.4.0 já integrada
.\_start.ps1 atualizar -AceitarMigracao
```

> **Trava de segurança:** sem `-AceitarMigracao`, o `atualizar` da produção **aborta antes de tocar em qualquer coisa** quando o
> código da pasta tem uma migração do banco mais nova que a revisão gravada na produção (é o caso da 0004). Foi pensada para
> que nenhum `atualizar` rotineiro (por exemplo para virar o leiaute da DPS) aplique a migração por engano.

O `atualizar` sobe a versão atual, **faz o backup** (`backups/producao/db-*.dump` + XML), reconstrói as imagens e o backend
aplica `alembic upgrade head` ao subir. Guarde o nome do dump gerado: é a sua rede de segurança.

## 3. Conferir DEPOIS

```powershell
docker exec -i nfse-enthus-prod-backend-1 sh -c 'python - snapshot --database-url "$DATABASE_URL" --out /tmp/depois.json --against /tmp/antes.json' < scripts\conferir_migracao.py
```

(copie `antes.json` para `/tmp/antes.json` do container, ou rode o `compare` no host com os dois arquivos):

```powershell
py -3 scripts\conferir_migracao.py compare antes.json depois.json
```

Esperado: `OK: nenhuma diferença nos dados de negócio (+1 evento(s) de auditoria novos, esperado)`. O evento novo é o
`seed.reference`, gravado a cada subida do container (já acontecia na v0.3.0). **Qualquer outra diferença = pare e use a
volta (seção 5).**

## 4. Validar sem emitir

- `.\_start.ps1 status` → `versao=0.4.0`, `nfse_env=producao`.
- Configurações → só a empresa ENTHUS, sem seletor; Clientes, Recorrências e Histórico iguais aos de antes.
- Emissão mensal → uma pré-emissão → **Validar** (não emitir): sem erros, ISS retido com a projeção de sempre.
- A primeira nota real da ENTHUS depois da atualização confere com o XML da DPS e o DANFSe de antes.
- Só depois cadastre a segunda empresa (Configurações → Empresas emitentes), coloque o certificado dela em
  `secrets/emitentes/<CNPJ>/` e faça a nota de teste dela na **homologação** antes de emitir em produção.

## 5. Voltar à v0.3.1 (ou v0.3.0)

> **Volte para a tag `v0.3.1`, não para a `v0.3.0`.** A v0.3.1 é a v0.3.0 + o seletor de leiaute da DPS
> (`NFSE_DPS_LAYOUT`, ver `VIRADA_LEIAUTE_NT009.md`); com `auto` a DPS da produção é idêntica à da v0.3.0. Se a virada
> do leiaute (SEFIN, prevista para 01/12/2026) já tiver ocorrido, a v0.3.0 **não consegue emitir**: ela só conhece o
> leiaute antigo. Mantenha a linha `NFSE_DPS_LAYOUT` do `.env.prod`: a v0.3.1 e a v0.4.0 a leem.

A imagem v0.3.0/v0.3.1 **não conhece** a revisão `0004` do banco (o entrypoint falha com "Can't locate revision") e o seu ORM não
preenche `issuer_id`. Por isso, **só voltar o código não funciona**: volte o banco primeiro.

### Caminho A — desfazer a migração (só enquanto houver **uma** empresa)

Com a v0.4.0 ainda no ar:

```powershell
docker exec nfse-enthus-prod-backend-1 alembic downgrade 0003
git checkout v0.3.1
.\_start.ps1 atualizar
```

O `downgrade` recusa-se (sem alterar nada) se existir mais de uma empresa. Foi provado em PostgreSQL com banco populado
(78 notas, todos os status): os dados voltam idênticos. Rode a fotografia (passo 3) para conferir.

### Caminho B — restaurar o backup (qualquer situação)

**Atenção: o que foi gravado depois do backup some do banco.** Notas emitidas na SEFIN depois dele continuam existindo na
SEFIN, mas não no banco: é preciso conferir no portal e reimportar/conciliar. Use só se o caminho A não servir.

```powershell
.\_start.ps1 stop
# subir só o postgres e restaurar o dump pré-migração sobre o banco da produção:
docker compose -p nfse-enthus-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.sefin.yml up -d postgres
docker compose -p nfse-enthus-prod --env-file .env.prod -f docker-compose.yml -f docker-compose.sefin.yml exec -T postgres pg_restore -U nfse -d nfse --clean --if-exists --no-owner < backups\producao\db-AAAAMMDD-HHMMSS.dump
git checkout v0.3.1
.\_start.ps1 atualizar
```

Ensaie este caminho em um banco temporário (`scripts/restore_test.sh`) antes do dia da atualização.

## Notas de operação

- Rode a migração com o sistema parado para as emissões e sem `pg_dump`/sessão externa aberta: a `0004` usa
  `lock_timeout` de 30 s e, se esbarrar em um lock, falha limpa (nada alterado) em vez de esperar sem limite.
- Duas subidas simultâneas do container não são suportadas durante a migração (o `atualizar` já sobe uma de cada vez).
- A pasta `secrets/emitentes` é criada pelo `_start.ps1`; a ENTHUS não precisa de nada nela.
