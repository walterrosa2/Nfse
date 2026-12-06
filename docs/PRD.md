# PRD — Emissor NFS-e ENTHUS

**Versão:** 0.1  
**Data:** 06/10/2026  
**Status:** Pronto para desenvolvimento inicial  
**Método:** Spec Driven Development (SDD)

---

## 1. Visão do Produto

Aplicação web para preparar, revisar e emitir mensalmente NFS-e da **ENTHUS CONSULTORIA LTDA** por integração com o **Emissor Público Nacional / SEFIN Nacional**, eliminando o preenchimento repetitivo no portal web.

O sistema deve priorizar segurança e controle: no MVP, as notas recorrentes serão preparadas automaticamente, mas a emissão dependerá de revisão e confirmação explícita do usuário.

### Problema atual
- Emissão mensal manual e repetitiva no portal nacional.
- Dados de clientes e descrições são frequentemente reaproveitados.
- Risco de erro de digitação, esquecimento ou emissão duplicada.
- Histórico fica disperso fora de um controle próprio.

### Objetivo
Permitir que, a cada competência:
1. o sistema gere pré-emissões a partir de recorrências;
2. o usuário revise valor, descrição e competência;
3. o sistema valide a DPS;
4. o backend envie a DPS à API oficial;
5. o retorno da NFS-e seja armazenado com XML, chave e metadados;
6. o histórico fique disponível para consulta.

---

## 2. Contexto Fiscal e Base Atual

### Prestador
- Razão social: ENTHUS CONSULTORIA LTDA
- CNPJ: 10.000.001/0001-90 (exemplo)
- Município: Uberlândia/MG
- Regime: Simples Nacional
- Certificado digital: A1, arquivo PFX fornecido separadamente
- A senha do certificado **não** faz parte deste documento e não deve ser versionada.

### Padrão observado nas NFS-e de setembro/2026
As quatro notas analisadas utilizam, como padrão recorrente:
- Código de Tributação Nacional: **08.02.01**
- NBS: **1.2205.19.00**
- Natureza: instrução/treinamento/orientação
- ISSQN: operação tributável
- ISSQN: não retido
- Prestador optante pelo Simples Nacional

### Notas de referência
| Cliente | CNPJ | NFS-e | DPS | Valor | Descrição |
|---|---|---:|---:|---:|---|
| EMPRESA ALFA CONSTRUCOES LTDA | 11.000.111/0001-14 | 126 | 87 | R$ 3.000,00 | Treinamento e implantação de soluções baseadas em IA |
| EMPRESA BETA CONSULTORIA LTDA | 12.000.222/0001-93 | 127 | 88 | R$ 7.000,00 | Treinamento e implantação de soluções baseadas em IA |
| EMPRESA GAMA AUDITORIA LTDA | 13.000.333/0001-62 | 128 | 89 | R$ 2.000,00 | Treinamento e implantação de soluções baseadas em IA |
| EMPRESA DELTA URBANISMO LTDA | 14.000.444/0001-31 | 130 | 91 | R$ 5.000,00 | Processo de formação em IA - Etapa 1 - Treinamentos. |

Total de referência das quatro notas: **R$ 17.000,00**.

### Base de clientes
O arquivo `Clientes.xlsx` possui **12 registros nomeados de clientes**, mais uma linha complementar com um segundo e-mail da EMPRESA LAMBDA.  
A EMPRESA DELTA URBANISMO não aparece nessa planilha e deve ser incluída como cadastro adicional, resultando em **13 clientes iniciais potenciais** na base consolidada.

---

## 3. Usuário e Perfil de Acesso

### Usuário principal
Administrador da ENTHUS responsável pela emissão das NFS-e.

### MVP
- Login obrigatório.
- Um único perfil funcional: `ADMIN`.
- Não implementar matriz complexa de permissões nesta fase.

---

## 4. Escopo do MVP

### Incluído
- Login.
- Cadastro/configuração da empresa emitente.
- Cadastro de clientes.
- Importação inicial dos clientes da planilha.
- Cadastro de modelo de serviço.
- Cadastro de recorrências mensais.
- Geração de pré-emissões por competência.
- Edição de valor, descrição e data de competência antes da emissão.
- Validação cadastral antes de liberar emissão.
- Geração do XML da DPS conforme XSD oficial vigente.
- Validação do XML contra XSD.
- Assinatura/uso do certificado A1 conforme exigência da integração oficial.
- Envio à SEFIN Nacional.
- Tratamento de sucesso e rejeição.
- Proteção contra duplicidade/idempotência.
- Armazenamento da NFS-e retornada.
- Histórico.
- Registro seguro de logs.
- Separação entre homologação e produção.

### Fora de escopo do MVP
- Emissão 100% automática sem confirmação humana.
- Multiempresa.
- Multiusuário com perfis/ACL avançados.
- Integração contábil/ERP.
- Cobrança/boleto/Pix.
- Envio automático por e-mail ao cliente.
- Cancelamento e substituição via interface.
- Aplicativo mobile nativo.
- Motor LLM para decidir regras fiscais.

Cancelamento/substituição deve ser considerado na arquitetura, mas implementado em fase posterior.

---

## 5. Fluxo Principal

```text
Clientes + Modelo de Serviço + Recorrências
                    |
                    v
          Gerar competência mensal
                    |
                    v
             Pré-emissões
                    |
        Revisar / editar / excluir
                    |
                    v
                Validar
                    |
                    v
            Confirmar emissão
                    |
                    v
            Montar XML da DPS
                    |
                    v
         Validar contra XSD oficial
                    |
                    v
       Assinar/autenticar com A1
                    |
                    v
          POST /nfse - SEFIN
             /             \
            v               v
         SUCESSO          REJEIÇÃO
            |               |
   XML + chave + nº       código/motivo
            |               |
            v               v
         Histórico      Corrigir/reemitir
```

---

## 6. Estados da Pré-emissão

- `RASCUNHO`
- `AGUARDANDO_REVISAO`
- `VALIDADO`
- `EMITINDO`
- `EMITIDO`
- `REJEITADO`
- `CANCELADO` (reservado para fase futura)

Transições devem ser explícitas. Não permitir edição de uma emissão já marcada como `EMITIDO`.

---

## 7. Entidades Funcionais

### 7.1 Empresa Prestadora
Campos principais:
- id
- razao_social
- cnpj
- municipio
- uf
- codigo_ibge
- cep
- endereco
- email
- telefone
- optante_simples
- regime_apuracao_sn
- ambiente_nfse
- certificado_ref
- ativo

### 7.2 Cliente
Campos:
- id
- razao_social
- documento
- tipo_documento (`CNPJ`/`CPF`)
- endereco
- municipio
- uf
- codigo_ibge
- cep
- email_principal
- emails_adicionais
- responsavel
- ativo
- status_cadastral (`COMPLETO`/`INCOMPLETO`)

### 7.3 Modelo de Serviço
Campos:
- id
- nome
- codigo_tributacao_nacional
- nbs
- descricao_padrao
- tipo_tributacao_issqn
- retencao_issqn
- municipio_incidencia
- ativo

Seed inicial:
- Nome: Treinamento / Implantação IA
- Código: 08.02.01
- NBS: 1.2205.19.00
- ISSQN: operação tributável
- Retenção: não retido

### 7.4 Recorrência
Campos:
- id
- cliente_id
- modelo_servico_id
- periodicidade
- valor_padrao
- descricao_padrao_override
- dia_sugerido_emissao
- data_inicio
- data_fim
- ativo

### 7.5 Pré-emissão
Campos:
- id
- recorrencia_id
- cliente_id
- competencia
- data_competencia
- valor_servico
- descricao_servico
- status
- origem (`RECORRENCIA`, `MANUAL`)
- hash_idempotencia
- created_at
- updated_at

### 7.6 Emissão/NFS-e
Campos:
- id
- pre_emissao_id
- numero_dps
- serie_dps
- numero_nfse
- chave_acesso
- data_emissao
- status
- xml_dps
- xml_nfse
- codigo_rejeicao
- mensagem_rejeicao
- protocolo/identificador, quando aplicável
- created_at

---

## 8. Requisitos Funcionais

### RF01 — Autenticação
O sistema deve exigir login antes de permitir acesso.

### RF02 — Configuração do emitente
Permitir manter os dados cadastrais necessários à emissão.

### RF03 — Certificado A1
Permitir configurar referência segura ao certificado PFX e sua senha sem expô-los no frontend ou no repositório.

### RF04 — Cadastro de clientes
Permitir incluir, editar, inativar e validar clientes.

### RF05 — Importação de clientes
Importar os dados iniciais do arquivo `Clientes.xlsx`, tratando a segunda linha de e-mail da EMPRESA LAMBDA como e-mail adicional, e não como novo cliente.

### RF06 — Qualidade cadastral
Clientes com campos obrigatórios incompletos devem permanecer com status `INCOMPLETO` e não podem ser emitidos.

### RF07 — Modelo de serviço
Permitir manter modelos fiscais/reutilizáveis de serviço.

### RF08 — Recorrências
Permitir vincular cliente + modelo de serviço + valor padrão + descrição padrão + periodicidade.

### RF09 — Geração mensal
Ao selecionar uma competência, gerar pré-emissões das recorrências ativas ainda não geradas.

### RF10 — Sugestão sem autorização automática
Os valores/descrições copiados do mês anterior são apenas sugestões e devem exigir revisão/confirmação.

### RF11 — Edição prévia
Permitir alterar valor e descrição antes da emissão.

### RF12 — Seleção
Permitir selecionar uma ou várias pré-emissões validadas para emissão.

### RF13 — Validação da DPS
Antes do envio, validar dados de negócio e XML contra o XSD oficial vigente.

### RF14 — Envio
Enviar cada DPS à API oficial da SEFIN Nacional.

### RF15 — Retorno de sucesso
Persistir XML da NFS-e, número, chave de acesso, data/hora e demais metadados retornados.

### RF16 — Retorno de rejeição
Persistir código/mensagem de rejeição e manter a pré-emissão disponível para correção.

### RF17 — Idempotência
Impedir emissão acidental duplicada da mesma recorrência/competência.

### RF18 — Histórico
Permitir consultar por competência, cliente, status, número da NFS-e e chave.

### RF19 — Ambientes
Permitir alternar de forma controlada entre homologação e produção por configuração de ambiente.

### RF20 — Logs
Registrar eventos técnicos sem certificado, senha, XML sensível completo ou segredos.

---

## 9. Regras de Negócio

### RN01
Uma recorrência ativa deve gerar no máximo uma pré-emissão automática por competência.

### RN02
Uma pré-emissão `EMITIDO` não pode ser reenviada.

### RN03
Antes de enviar, gerar e verificar uma chave/hash de idempotência com, no mínimo:
- empresa;
- cliente;
- recorrência;
- competência.

### RN04
Se houver tentativa de nova emissão para a mesma recorrência/competência, bloquear e exigir ação explícita de exceção futura.

### RN05
A sequência da DPS não deve ser presumida a partir das notas anteriores. A aplicação deve manter controle próprio e validar a existência/conflito conforme os mecanismos disponibilizados pela API oficial.

### RN06
Regras fiscais não devem ficar espalhadas em componentes de tela. Devem ser centralizadas em domínio/configuração.

### RN07
O valor padrão da recorrência é sugestão; o valor efetivamente enviado é o da pré-emissão validada.

### RN08
A descrição padrão do modelo pode ser sobrescrita na recorrência e novamente ajustada na pré-emissão.

### RN09
O certificado A1 deve ser acessível apenas pelo backend.

### RN10
O schema/XSD oficial deve ser tratado como fonte de validação do XML, evitando construção livre sem validação.

---

## 10. Requisitos Não Funcionais

### RNF01 — Segurança
- HTTPS obrigatório em produção.
- Senhas com hash forte.
- PFX fora do frontend e fora do Git.
- Segredos via Docker Secret ou solução equivalente.
- Nunca registrar senha do certificado.
- Nunca retornar o PFX via API interna.

### RNF02 — Auditabilidade
Registrar:
- usuário;
- data/hora;
- ação;
- entidade;
- resultado;
- correlação da requisição.

### RNF03 — Integridade
Transações de banco devem impedir estados parciais entre “enviando” e “emitido”.

### RNF04 — Resiliência
Timeouts, falhas de rede e erros 5xx da API externa devem ser tratados separadamente de rejeições fiscais.

### RNF05 — Observabilidade
Logs estruturados com `correlation_id`.

### RNF06 — Manutenibilidade
Camada de integração com SEFIN isolada da regra de negócio.

### RNF07 — Testabilidade
Serviço externo deve possuir adapter/mock para testes sem emissão real.

### RNF08 — LGPD
Armazenar somente dados pessoais necessários ao processo fiscal/operacional.

---

## 11. Dados Iniciais de Outubro/2026

Criar como **pré-emissões sugeridas**, nunca como autorizações automáticas:

| Cliente | Valor sugerido | Descrição sugerida |
|---|---:|---|
| EMPRESA ALFA | R$ 3.000,00 | Treinamento e implantação de soluções baseadas em IA |
| EMPRESA BETA | R$ 7.000,00 | Treinamento e implantação de soluções baseadas em IA |
| EMPRESA GAMA | R$ 2.000,00 | Treinamento e implantação de soluções baseadas em IA |
| EMPRESA DELTA URBANISMO | R$ 5.000,00 | Processo de formação em IA - Etapa 1 - Treinamentos. |

Total sugerido: **R$ 17.000,00**.

---

## 12. Pendências de Saneamento de Dados

Antes de habilitar emissão para todos os clientes:
- EMPRESA NI CONTABILIDADE: município aparece como `Barretos / S`; validar UF.
- EMPRESA ZETA: município e CEP não estão em campos próprios na planilha; o CEP aparece embutido no endereço.
- EMPRESA LAMBDA: consolidar os dois e-mails financeiros.
- EMPRESA DELTA: cadastrar no cadastro mestre usando os dados de referência.

---

## 13. Critérios de Aceite do MVP

### CA01
Dado um cliente completo e uma recorrência ativa, quando o usuário gerar a competência 10/2026, então o sistema deve criar a pré-emissão correspondente uma única vez.

### CA02
Dado uma pré-emissão, quando o usuário alterar valor ou descrição, então o sistema deve persistir a alteração antes da validação.

### CA03
Dado XML inválido contra o XSD, quando o usuário tentar emitir, então o sistema deve bloquear o envio e mostrar erro de validação.

### CA04
Dado retorno de rejeição da SEFIN, quando a API responder, então o sistema deve armazenar código/motivo e marcar `REJEITADO`, sem marcar a nota como emitida.

### CA05
Dado retorno de sucesso, quando a NFS-e for gerada, então o sistema deve persistir XML, número e chave e marcar `EMITIDO`.

### CA06
Dado uma emissão já concluída para a recorrência/competência, quando ocorrer nova tentativa, então o sistema deve bloquear por idempotência.

### CA07
Dado ambiente de homologação, quando a aplicação iniciar, então nenhuma configuração de produção deve ser usada inadvertidamente.

### CA08
Dado um usuário não autenticado, quando acessar rota protegida, então deve receber acesso negado.

### CA09
Dado um log de emissão, então senha/PFX não podem constar no log.

---

## 14. Integração Oficial

A integração deve usar a documentação oficial vigente do Sistema Nacional NFS-e.

Operações confirmadas para o MVP:
- Recepção de XML de DPS para geração síncrona: `POST /nfse`
- Consulta de NFS-e por chave de acesso, quando necessário.

**Regra de implementação:** o agente de desenvolvimento deve baixar/usar o XSD vigente no início da implementação e registrar a versão adotada. Não codificar campos não confirmados apenas por inferência.

Referências oficiais:
- https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual
- https://www.gov.br/nfse/pt-br/nfs-e-via/documentacao-tecnica/arquivos-dos-esquemas-xsd

---

## 15. Definição de Pronto

O MVP estará pronto quando:
1. rodar via Docker em homologação;
2. autenticação funcionar;
3. base de clientes estiver importada/saneável;
4. outubro/2026 puder ser gerado como pré-emissão;
5. XML DPS válido puder ser produzido;
6. uma emissão de teste for concluída no ambiente oficial de homologação;
7. erro/rejeição for tratado sem corromper estado;
8. idempotência for comprovada;
9. histórico recuperar a emissão;
10. README e instruções de deploy estiverem atualizados.

---

## 16. Risco Principal

O maior risco é implementar o XML/assinatura com base em exemplos desatualizados. A fonte de verdade deve ser sempre a **documentação e o XSD oficial vigentes** no momento da implementação e homologação.
