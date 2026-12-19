# StudioMusic AI Motion — arquitectura inicial

## Objectivo

Adicionar geração verdadeira de movimento a partir de fotografias. O FFmpeg continua responsável apenas pela montagem final (clips, música, voz, títulos e transições); não é considerado um modelo de animação.

## Arquitectura

1. O backend StudioMusic no Render autentica o utilizador, valida plano e quotas e guarda originais no R2 privado.
2. A fila PostgreSQL reserva o trabalho.
3. O worker Python de GPU, executado separadamente do Render web, recebe uma fotografia e uma instrução de movimento.
4. Um modelo aberto de image-to-video gera um clip MP4 real.
5. O backend valida o clip, monta-o com a música/voz via FFmpeg e guarda o resultado final no R2.
6. Histórico, downloads, retenção e quotas continuam a usar as tabelas e rotas existentes.

## Primeira camada de integração

`video_motion.py` define o contrato `MotionRequest`, `MotionResult`, `MotionProvider` e um adaptador HTTP para um worker GPU Python. O worker devolve bytes MP4 através de `POST /v1/image-to-video`.

A camada está deliberadamente desligada por defeito. O actual processo de geração não foi alterado nesta primeira etapa e continua a usar o renderizador existente até o worker GPU ser instalado, testado e explicitamente activado. Não definir `MOTION_PROVIDER=http_worker` antes de existir um worker compatível.

## Variáveis de ambiente (configurar apenas quando o worker existir)

- `MOTION_PROVIDER=disabled` (predefinição segura)
- `MOTION_WORKER_URL=https://<endereco-do-worker>`
- `MOTION_WORKER_TOKEN=<segredo-partilhado>`
- `MOTION_WORKER_TIMEOUT_SECONDS=900`

Não colocar tokens, URLs privadas com credenciais ou chaves no GitHub. O adaptador exige HTTPS e autenticação Bearer.

## Selecção inicial dos modelos

- **LTX-2.5**: candidato principal para image-to-video e geração multi-cena. Antes de produção, validar a licença exacta dos pesos e os requisitos de GPU. O código de inferência e os pesos podem ter licenças diferentes.
- **Wan2.1 I2V**: candidato alternativo para comparação de qualidade e movimentos humanos. As variantes I2V de 14B exigem infra-estrutura GPU substancial.
- **LivePortrait**: candidato especializado para animação facial; não substitui um modelo geral de corpo inteiro/dança.
- **Google Veo**: adaptador futuro, isolado e desligado até haver confirmação explícita de custos, facturação e limites.

## Regras de segurança e produto

- Não activar chamadas pagas automaticamente.
- Não descarregar pesos de IA no arranque do serviço Render.
- Não executar inferência pesada no processo web de 512 MB.
- Não chamar zoom/pan de animação IA.
- Cada resultado deve registar provider/model e distinguir `real_ai_animation` de `camera_effects_only`.
- Falha do motor real não deve fazer fallback silencioso para um slideshow apresentado como animação.
- Testar com imagens próprias ou autorizadas e verificar as licenças dos modelos e datasets antes de comercialização.

## Próximas etapas

1. Criar um worker Python separado, com GPU, contrato HTTP autenticado e limites de tamanho/duração.
2. Instalar e comparar LTX-2.5 e Wan I2V num ambiente GPU de teste.
3. Integrar o worker no ciclo `_render_job`, mantendo o fallback explícito e identificado como efeitos de câmara.
4. Acrescentar ao formulário de vídeo o campo de instrução de movimento e as opções de duração/formato.
5. Testar ponta a ponta: upload, animação real, montagem, R2, histórico, download, falhas e devolução de quotas.
6. Só depois activar para utilizadores por plano/feature flag.
