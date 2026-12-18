# StudioMusic Video AI — primeira fase

## O que está implementado

- Motor local de montagem com FFmpeg em `video_engine.py`.
- Aceita imagens JPG/JPEG/PNG/WebP e áudio MP3/WAV/M4A/AAC/OGG.
- Preserva o áudio original e produz MP4 H.264/AAC.
- Modos iniciais: movimento cinematográfico e efeito de profundidade por zoom.
- Resoluções suportadas pelo motor: 720p e 1080p.

## Custos e limites

O motor não chama Gemini, Veo, serviços de geração de vídeo pagos nem qualquer API externa. O custo de execução é o consumo de CPU, memória, tráfego e armazenamento do servidor. Portanto, “sem API paga” não significa capacidade ilimitada ou custo operacional absolutamente zero.

## Dependências do servidor

O ambiente de execução precisa de `ffmpeg` e `ffprobe` instalados no sistema, com suporte a `libx264` e AAC. O pacote Python `boto3` já consta nas dependências atuais, mas a configuração e a validação do bucket R2 ainda precisam ser concluídas antes de disponibilizar downloads persistentes.

## O que falta antes de ativar aos utilizadores

1. Instalar e verificar FFmpeg/FFprobe no serviço Render.
2. Confirmar as variáveis e permissões do bucket Cloudflare R2.
3. Criar tabela de projetos/tarefas e quotas mensais no PostgreSQL.
4. Implementar endpoints autenticados de upload, geração, estado, histórico e download.
5. Aplicar limites por plano no backend e testes de isolamento entre utilizadores.
6. Integrar a página Video AI na navegação existente e testar em telemóvel.

**Não ativar a funcionalidade pública antes de concluir os pontos acima.** A pasta temporária do Render não é armazenamento permanente e pode ser apagada em reinícios ou novos deploys.
