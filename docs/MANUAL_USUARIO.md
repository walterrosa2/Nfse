# Manual do usuário — Emissor NFS-e ENTHUS

## Rotina mensal (resumo)

1. **Emissão mensal** → confira a competência (‹ ›) → **Gerar competência**
2. Revise cada linha: **Editar** para ajustar valor, descrição ou data de competência
3. **Validar pendentes**: as linhas com problema mostram as pendências em amarelo
4. **Selecionar validadas** → **Emitir selecionadas** → confira o total, marque a confirmação → **Emitir**
5. Confira o resultado. Notas emitidas aparecem em **Histórico**, com o XML para download

## Telas

### Emissão mensal
- **Gerar competência:** cria uma pré-emissão por recorrência ativa. Repetir não duplica nada.
- **Avulsa:** cria uma pré-emissão fora das recorrências (serviço pontual).
- Os valores e descrições gerados são **sugestões**. Nada é emitido sem a sua confirmação.
- Situações:
  | Situação | Significado |
  |---|---|
  | Aguardando revisão | gerada ou alterada; precisa ser validada |
  | Validado | pronta para emitir (pode ser selecionada) |
  | Emitindo | enviada; aguardando resultado ou conciliação |
  | Emitido | NFS-e gerada; não pode ser editada nem reenviada |
  | Rejeitado | a SEFIN recusou; veja o motivo, corrija e valide de novo |
- Editar uma pré-emissão validada a devolve para "Aguardando revisão".
- Clientes com **ISS retido** mostram o selo *ISS retido 3,06%* e o **valor líquido** previsto (valor − ISS). A tela de
  confirmação da emissão lista o ISS retido e o líquido de cada nota. Os valores oficiais são calculados pela SEFIN.
- A **data de competência** precisa estar no mês da competência e não pode ser futura.

### Conciliação ("Pendente de conciliação")
Quando a SEFIN não responde (queda, lentidão, erro 5xx), o sistema **não sabe** se a nota foi gerada.
Para evitar nota em duplicidade, ele bloqueia o reenvio. Clique em **Conciliar**:
- se a nota existe na SEFIN, ela é registrada como Emitida;
- se não existe, a pré-emissão volta para "Validado" e pode ser emitida de novo com segurança.

### Clientes
- **Importar planilha:** lê o `Clientes.xlsx`. Reimportar não sobrescreve correções feitas na tela.
- Badge **Incompleto:** falta CPF/CNPJ válido, e-mail, CEP, município, UF ou código IBGE. O cliente não pode ser emitido até a correção.
- Município: digite e escolha na lista (código IBGE oficial).
- Endereço completo (logradouro, número e bairro) é obrigatório para o cadastro ficar completo e vai na nota.
- **ISS retido pelo tomador** (Clientes → Editar → *Tributação*): marque para os clientes que recolhem o ISS e pagam
  o valor líquido (ex.: cliente marcado com retenção). A nota sai como "Retido pelo Tomador", com a alíquota do ISS no Simples
  definida em Configurações. Só vale para tomador com CNPJ.

### Recorrências
Cada recorrência liga um cliente a um modelo de serviço, um valor sugerido e uma descrição opcional.
Use início e fim para controlar a vigência. Desative para parar de gerar.

### Modelos de serviço
Guardam os códigos fiscais: tributação nacional (08.02.01), NBS e tipo de ISSQN.
Alterações valem só para emissões futuras; as notas já emitidas ficam preservadas no XML.

### Histórico
Filtre por competência, cliente, situação, número ou chave. **Abrir** mostra todos os dados, a trilha de
auditoria e os botões de download do XML da DPS e da NFS-e.

### Mais de uma empresa (multi-emitente)
O emissor atende mais de uma empresa. Com **duas ou mais empresas ativas**, aparece o seletor **Empresa emissora** no
menu lateral. A escolha vale para todas as telas e **para esta aba do navegador** (outra aba pode estar em outra empresa).
- **Cada empresa tem os seus dados**: clientes, modelos de serviço, recorrências, emissão mensal, histórico,
  numeração da DPS, certificado A1 e identidade do e-mail. O mesmo CNPJ de tomador pode existir nas duas empresas.
- **Confira sempre a empresa** antes de emitir: ela aparece na Emissão mensal ("Emitindo por …") e na janela de
  confirmação. O sistema recusa um lote que misture empresas.
- **Nova empresa**: Configurações → *Empresas emitentes* → *Nova empresa*. Ela nasce com o **envio automático de e-mail
  desligado** e sem certificado.
- **Certificado A1 da empresa**: coloque `cert.pfx` e `password` em `secrets/emitentes/<CNPJ>/` e reinicie
  (`.\_start.ps1 stop` e `.\_start.ps1`). O CNPJ do certificado precisa ser o da empresa. A ENTHUS não muda.
- **Antes de emitir em produção por uma empresa nova**, faça uma nota de teste na homologação com o certificado dela.
- Empresas não são excluídas: use *Desativar*. A empresa **padrão** (ENTHUS) e a única ativa não podem ser desativadas.
- Depois da primeira emissão, **CNPJ e município** da empresa ficam bloqueados.

#### Empresa MEI
Em *Simples Nacional* escolha **2 - MEI**. Os campos de regime de apuração, tributos aprox. e alíquota do ISS somem: a
DPS do MEI não os leva. **Cliente de empresa MEI não pode ter "ISS retido pelo tomador"** (a validação avisa). A
inscrição municipal só deve ser preenchida se o município exigir.

### Configurações
Mostra o ambiente (Homologação/Produção), o estado do certificado A1 e os dados do emitente.
O campo **Tributos aprox. do SN (%)** é obrigatório: é o percentual aproximado de tributos do Simples
Nacional que vai na nota (consulte sua contabilidade).
O campo **Alíquota do ISS no Simples (%)** só é usado nas notas de clientes com ISS retido. É a alíquota do ISS na
faixa do Simples em que a empresa está (3,06% nas notas 125 e 134), entre 1,80% e 5,00%. **Atualize quando mudar a
faixa do PGDAS-D** (confirme com a contabilidade). Sem ela, as notas desses clientes ficam bloqueadas na validação.

## Interpretando rejeições comuns

| Código | O que fazer |
|---|---|
| E0015 | Data de competência posterior à emissão: ajuste a data |
| E0316 | NBS inexistente: revise o modelo de serviço |
| E0314 | Código de tributação municipal inválido: revise o modelo |
| E0148 | E-mail inválido |
| E0714–E0718 | Problema na assinatura ou no certificado: acione o suporte técnico |
| E0014 | DPS já processada: use **Conciliar** |
| E0621 / E0595 | ISS retido sem alíquota, abaixo de 1,80% ou acima de 5%: ajuste a *Alíquota do ISS no Simples* em Configurações |
| E0237 | ISS retido exige o endereço completo do tomador: complete o cadastro do cliente |

## E-mail de faturamento (automático)

Logo após a emissão, o sistema envia ao cliente um e-mail com o **PDF** e o **XML** da NFS-e.
- **Por cliente** (Clientes → Editar → *E-mail de faturamento*): liga ou desliga o envio automático, define
  destinatários (Para), cópia (Cc), assunto e corpo próprios. Em branco, usa o e-mail principal mais os adicionais
  e o modelo padrão.
- **Modelo padrão** (Configurações → *E-mail de faturamento*). As variáveis entram com um clique:
  `{cliente}`, `{competencia}`, `{numero_nfse}`, `{valor}`, `{valor_liquido}`, `{iss_retido}`, `{descricao}`,
  `{data_emissao}`, `{chave}`, `{link_consulta}`, `{empresa}`. `{valor_liquido}` e `{iss_retido}` vêm do XML oficial
  da NFS-e (úteis para clientes com ISS retido). O botão *Enviar e-mail de teste* confere o SMTP.
- **PDF:** o sistema tenta o DANFSe oficial do governo; se estiver indisponível, gera o PDF a partir do XML oficial.
- **Histórico → Abrir:** prévia do e-mail, *Enviar/Reenviar e-mail* e o histórico de envios (automático/manual,
  sucesso/falha). A coluna *E-mail* do Histórico mostra Enviado / Falha / Não enviado.
- Falha de e-mail **não afeta** a nota. Basta reenviar pelo detalhe.
- Na homologação, todos os e-mails vão para o seu endereço, nunca para os clientes.
