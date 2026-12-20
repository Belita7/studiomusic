# StudioMusic AI Sales Agent — configuração

## Prospecção Inteligente (nova etapa)\n\n- Pesquisa on-demand com Gemini `gemini-2.5-flash-lite` e Google Search grounding, usando `GEMINI_API_KEY` já usada pelos recursos Gemini do backend.\n- Segmentos: estúdios de gravação, agências de publicidade, músicos profissionais e músicos amadores; mercados Angola e internacional.\n- Guarda nome, segmento, país, website/perfil público, URL de fonte, resumo e pontuação de adequação.\n- Deduplicação por nome, segmento e país; revisão administrativa aprovar/rejeitar.\n- A pesquisa não recolhe emails e não cria consentimento. Aprovar uma oportunidade não a torna elegível para campanhas nem envia mensagens.\n- A resposta só é guardada quando a URL de fonte corresponde a uma fonte devolvida pelo Google Search grounding.\n\nEndpoints adicionais: `POST /api/admin/sales-agent/prospecting/search`, `GET /api/admin/sales-agent/prospecting`, `PATCH /api/admin/sales-agent/prospecting/{id}`.\n\n## O que esta primeira versão disponibiliza

- CRM comercial separado dos dados de utilizadores e músicas.
- Registo e classificação de artistas, estúdios, agências, empresas e promotores.
- Mercados Angola e internacional.
- Estados de oportunidade e histórico de actividade.
- Campanhas em português, inglês e francês, inicialmente em rascunho.
- Aprovação administrativa obrigatória.
- Envio opcional pela API transaccional do Brevo (preferencial) ou SMTP, apenas para contactos com `consent_status=opted_in` e `do_not_contact=false`.
- Uma campanha passa a concluída após a tentativa de envio, evitando reenvio acidental.
- O envio bloqueia a linha da campanha no PostgreSQL, impedindo duas execuções simultâneas da mesma campanha.
- O consentimento e o estado de não contactar são novamente verificados e bloqueados por contacto imediatamente antes do envio.

**Limite importante:** se o processo ou a ligação cair depois de o servidor SMTP aceitar uma mensagem, mas antes de a transacção da base de dados ser confirmada, essa mensagem pode voltar a ser enviada numa tentativa posterior. Esta versão reduz duplicações concorrentes, mas ainda não garante entrega exactamente uma vez. Para essa garantia será necessária uma fila/outbox de entregas por contacto, com identificador único e recuperação própria.

## Segurança e autonomia

A aprovação de uma campanha não envia mensagens. O envio exige uma acção explícita no painel e configuração SMTP. Não existe recolha automática de emails, scraping, agendamento ou resposta autónoma nesta primeira entrega. Estas capacidades serão adicionadas depois de testar a qualidade dos contactos e das mensagens.

Não importes listas compradas nem marques consentimento sem uma autorização real. Regista pedidos de remoção como opt-out e respeita-os.

## Variáveis no Render\n\nA prospecção inteligente usa `GEMINI_API_KEY`. O modelo está fixado em `gemini-2.5-flash-lite` e a pesquisa usa Google Search grounding. Não é necessária uma nova chave se a variável Gemini já estiver configurada para o Video AI. A quota e disponibilidade dependem do projecto Google.\n\n## Variáveis opcionais de email no Render

**Brevo (preferencial):** configurar apenas depois de validar o remetente no painel Brevo. A chave API é um segredo e nunca deve ser colocada no GitHub, no frontend ou neste documento.

- `BREVO_API_KEY`: chave API v3 do Brevo.
- `BREVO_FROM_EMAIL`: endereço de remetente verificado no Brevo.
- `BREVO_FROM_NAME`: nome apresentado ao destinatário (opcional; predefinição `StudioMusic.AI`).

A aplicação guarda o `messageId` devolvido pelo Brevo na auditoria. O estado `sent` nesta fase significa **aceite pelo Brevo**, não confirmação de chegada à caixa de entrada. A confirmação de entrega, rejeição ou bounce será acrescentada numa etapa própria de webhooks.

**SMTP alternativo:** configurar apenas quando existir uma conta de envio autorizada:

- `SMTP_HOST`: servidor SMTP.
- `SMTP_PORT`: normalmente 587 para STARTTLS ou 465 para SSL.
- `SMTP_USERNAME`: utilizador SMTP.
- `SMTP_PASSWORD`: palavra-passe ou token SMTP.
- `SMTP_FROM`: remetente verificado, por exemplo `StudioMusic.AI <contacto@teudominio>`.
- `SMTP_USE_SSL`: `true` para SSL directo; caso contrário usa STARTTLS.

O Brevo tem prioridade quando `BREVO_API_KEY` e `BREVO_FROM_EMAIL` estão definidos; caso contrário, a aplicação pode usar SMTP se `SMTP_HOST` e `SMTP_FROM` estiverem definidos. Sem qualquer um destes pares, o envio fica desactivado. Nunca guardar credenciais no GitHub nem no frontend.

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
