# StudioMusic AI Sales Agent — configuração

## O que esta primeira versão disponibiliza

- CRM comercial separado dos dados de utilizadores e músicas.
- Registo e classificação de artistas, estúdios, agências, empresas e promotores.
- Mercados Angola e internacional.
- Estados de oportunidade e histórico de actividade.
- Campanhas em português, inglês e francês, inicialmente em rascunho.
- Aprovação administrativa obrigatória.
- Envio SMTP opcional, apenas para contactos com `consent_status=opted_in` e `do_not_contact=false`.
- Uma campanha passa a concluída após a tentativa de envio, evitando reenvio acidental.

## Segurança e autonomia

A aprovação de uma campanha não envia mensagens. O envio exige uma acção explícita no painel e configuração SMTP. Não existe recolha automática de emails, scraping, agendamento ou resposta autónoma nesta primeira entrega. Estas capacidades serão adicionadas depois de testar a qualidade dos contactos e das mensagens.

Não importes listas compradas nem marques consentimento sem uma autorização real. Regista pedidos de remoção como opt-out e respeita-os.

## Variáveis opcionais de email no Render

Configurar apenas quando existir uma conta de envio autorizada:

- `SMTP_HOST`: servidor SMTP.
- `SMTP_PORT`: normalmente 587 para STARTTLS ou 465 para SSL.
- `SMTP_USERNAME`: utilizador SMTP.
- `SMTP_PASSWORD`: palavra-passe ou token SMTP.
- `SMTP_FROM`: remetente verificado, por exemplo `StudioMusic.AI <contacto@teudominio>`.
- `SMTP_USE_SSL`: `true` para SSL directo; caso contrário usa STARTTLS.

Sem `SMTP_HOST` e `SMTP_FROM`, o envio fica desactivado. Nunca guardar credenciais no GitHub nem no frontend.

## Endpoints administrativos

Todos exigem JWT válido e permissão de administrador:

- `GET /api/admin/sales-agent/overview`
- `GET /api/admin/sales-agent/leads`
- `POST /api/admin/sales-agent/leads`
- `PATCH /api/admin/sales-agent/leads/{id}`
- `GET /api/admin/sales-agent/campaigns`
- `POST /api/admin/sales-agent/campaigns`
- `POST /api/admin/sales-agent/campaigns/{id}/approve`
- `POST /api/admin/sales-agent/campaigns/{id}/send`
- `GET /api/admin/sales-agent/events`

As tabelas `sales_leads`, `sales_campaigns` e `sales_agent_events` são criadas na inicialização do backend. Nenhuma tabela de utilizadores, pagamentos, músicas ou créditos é alterada.
