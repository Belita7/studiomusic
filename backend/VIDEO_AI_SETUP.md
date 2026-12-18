# StudioMusic Video AI — primeira fase

## O que está implementado

- Motor local de montagem com FFmpeg em `video_engine.py`.
- Adaptador privado Cloudflare R2 em `video_storage.py`, com upload, links temporários, eliminação e teste de acesso ao bucket.
- O adaptador aceita os dois conjuntos de nomes já existentes: `CLOUDFLARE_R2_*` e `R2_*`.
- Aceita imagens JPG/JPEG/PNG/WebP e áudio MP3/WAV/M4A/AAC/OGG.
- Preserva o áudio original e produz MP4 H.264/AAC.
- Modos iniciais: movimento cinematográfico e efeito de profundidade por zoom.
- Resoluções suportadas pelo motor: 720p e 1080p.
- `apt.txt` declara FFmpeg como dependência de sistema para o deploy Render.

## Custos e limites

O motor não chama Gemini, Veo, serviços de geração de vídeo pagos nem qualquer API externa. O custo de execução é o consumo de CPU, memória, tráfego e armazenamento do servidor. Portanto, “sem API paga” não significa capacidade ilimitada ou custo operacional absolutamente zero.

## Dependências do servidor

O ambiente de execução precisa de `ffmpeg` e `ffprobe` instalados no sistema, com suporte a `libx264` e AAC. O ficheiro `apt.txt` contém o pacote `ffmpeg`. Para o Render o reconhecer, confirme que o **Root Directory** do serviço aponta para `backend` (a mesma pasta onde estão `requirements.txt` e `apt.txt`). Depois do deploy, é obrigatório confirmar no log que FFmpeg/FFprobe estão disponíveis; a simples presença do ficheiro não comprova a instalação.

O pacote Python `boto3` já consta nas dependências atuais. O adaptador reutiliza as variáveis já presentes no Render. Aceita `CLOUDFLARE_R2_ACCOUNT_ID` ou `R2_ACCOUNT_ID` (ou `R2_ENDPOINT`), `CLOUDFLARE_R2_ACCESS_KEY_ID` ou `R2_ACCESS_KEY_ID`, `CLOUDFLARE_R2_SECRET_ACCESS_KEY` ou `R2_SECRET_ACCESS_KEY`, e `CLOUDFLARE_R2_BUCKET` ou `R2_BUCKET_NAME`. Opcionalmente aceita `CLOUDFLARE_R2_PUBLIC_URL` ou `R2_PUBLIC_URL`, mas os downloads são feitos por links assinados temporários e o bucket deve permanecer privado. Não criar variáveis duplicadas nem guardar chaves no GitHub.

Foi acrescentado o diagnóstico administrativo `GET /api/admin/video/system-check` (exige JWT de administrador). Depois do deploy, chamar esse endpoint com o token do admin para confirmar FFmpeg/FFprobe e testar o acesso ao bucket R2. O teste usa `head_bucket` e não faz upload de ficheiros.

## Verificações obrigatórias antes de activar aos utilizadores

A API autenticada, as tabelas PostgreSQL, as quotas e a página integrada já estão nesta branch. Antes de publicar, ainda é necessário:

1. Confirmar no Render que o **Root Directory** é `backend`, para instalar `apt.txt` e `requirements.txt` desta pasta.
2. Fazer deploy de teste e chamar `GET /api/admin/video/system-check` com uma sessão de administrador. Confirmar FFmpeg, FFprobe e ligação ao bucket R2.
3. Testar criação de projecto, upload, geração, histórico, download e eliminação com contas de planos diferentes.
4. Configurar um Render Cron Job diário, com Root Directory `backend`, comando `python video_cleanup.py` e as mesmas variáveis de ambiente do serviço web.
5. Confirmar o comportamento em reinícios do Render antes de abrir a funcionalidade ao público.

**Fila de geração:** os pedidos ficam registados na tabela `video_projects` com estado `queued`. Um worker em segundo plano consulta PostgreSQL, reserva cada trabalho com `FOR UPDATE SKIP LOCKED` (evitando que duas instâncias o processem ao mesmo tempo) e executa a montagem. Se o processo cair durante a geração, um trabalho que permaneça em `processing` por mais de 30 minutos volta automaticamente a `queued` e é tentado novamente. As informações necessárias para repor as quotas em caso de falha também ficam guardadas na base de dados. A pasta temporária continua a ser apenas para processamento; imagens, música e resultado permanecem no R2 privado.

**Não activar a funcionalidade pública antes de concluir estas verificações.**
