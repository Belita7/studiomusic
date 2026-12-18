# StudioMusic Video AI — primeira fase

## O que está implementado

- Motor local de montagem com FFmpeg em `video_engine.py`.
- Aceita imagens JPG/JPEG/PNG/WebP e áudio MP3/WAV/M4A/AAC/OGG.
- Preserva o áudio original e produz MP4 H.264/AAC.
- Modos iniciais: movimento cinematográfico e efeito de profundidade por zoom.
- Resoluções suportadas pelo motor: 720p e 1080p.
- `apt.txt` declara FFmpeg como dependência de sistema para o deploy Render.

## Custos e limites

O motor não chama Gemini, Veo, serviços de geração de vídeo pagos nem qualquer API externa. O custo de execução é o consumo de CPU, memória, tráfego e armazenamento do servidor. Portanto, “sem API paga” não significa capacidade ilimitada ou custo operacional absolutamente zero.

## Dependências do servidor

O ambiente de execução precisa de `ffmpeg` e `ffprobe` instalados no sistema, com suporte a `libx264` e AAC. O ficheiro `apt.txt` contém o pacote `ffmpeg`. Para o Render o reconhecer, confirme que o **Root Directory** do serviço aponta para `backend` (a mesma pasta onde estão `requirements.txt` e `apt.txt`). Depois do deploy, é obrigatório confirmar no log que FFmpeg/FFprobe estão disponíveis; a simples presença do ficheiro não comprova a instalação.

O pacote Python `boto3` já consta nas dependências atuais. Para preparar a integração R2, configurar no Render (Environment) as variáveis `CLOUDFLARE_R2_ACCOUNT_ID`, `CLOUDFLARE_R2_ACCESS_KEY_ID`, `CLOUDFLARE_R2_SECRET_ACCESS_KEY` e `CLOUDFLARE_R2_BUCKET`. Opcionalmente, `CLOUDFLARE_R2_PUBLIC_URL` define a base pública de leitura. Não guardar chaves no GitHub.

Foi acrescentado o diagnóstico administrativo `GET /api/admin/video/system-check` (exige JWT de administrador). Depois do deploy, chamar esse endpoint com o token do admin para confirmar a presença de FFmpeg/FFprobe e das variáveis R2. O diagnóstico não escreve nem lê objetos no bucket; esse teste será feito quando o adaptador de armazenamento for integrado.

## O que falta antes de ativar aos utilizadores

1. Fazer deploy de teste e verificar FFmpeg/FFprobe no Render.
2. Confirmar as variáveis e permissões do bucket Cloudflare R2.
3. Criar tabela de projetos/tarefas e quotas mensais no PostgreSQL.
4. Implementar endpoints autenticados de upload, geração, estado, histórico e download.
5. Aplicar limites por plano no backend e testes de isolamento entre utilizadores.
6. Integrar a página Video AI na navegação existente e testar em telemóvel.

**Não ativar a funcionalidade pública antes de concluir os pontos acima.** A pasta temporária do Render não é armazenamento permanente e pode ser apagada em reinícios ou novos deploys.
