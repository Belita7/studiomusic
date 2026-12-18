"use strict";
const VIDEO_API="https://studiomusic.onrender.com/api/video";
const $=id=>document.getElementById(id);
let activeProjectId=null, pollHandle=null, generatedStoryboard=null, maxVideoDuration=30, selectedAudioDuration=null, audioMetadataPromise=Promise.resolve();
const recordedVoiceFiles=new Map();
function clearRecordedVoiceFiles(){for(const item of recordedVoiceFiles.values())if(item.url)URL.revokeObjectURL(item.url);recordedVoiceFiles.clear();}
const token=()=>localStorage.getItem("access_token");
function authHeaders(){const t=token();if(!t){location.href="login.html";throw new Error("Inicia sessão para utilizar o Video AI.");}return {Authorization:"Bearer "+t};}
async function api(path,options={}){const headers={...authHeaders(),...(options.headers||{})};const response=await fetch(VIDEO_API+path,{...options,headers});let data={};try{data=await response.json();}catch{}if(!response.ok){const error=new Error(data.detail||"Não foi possível concluir o pedido.");error.status=response.status;error.data=data;throw error;}return data;}
function message(text,error=false){$("formMessage").textContent=text;$("formMessage").style.color=error?"#ff9999":"#ffc078";}
function prettyStatus(status){return ({draft:"Em preparação",queued:"Na fila",processing:"A gerar",completed:"Concluído",failed:"Falhou",deleted:"Apagado"})[status]||status;}
function formatDate(value){if(!value)return "—";const d=new Date(value);return Number.isNaN(d.getTime())?"—":d.toLocaleString("pt-PT");}
async function loadLimits(){const data=await api("/limits");const l=data.limits||{};$("planName").textContent=data.plan||"—";$("videosRemaining").textContent=data.remaining?.videos===null?"Ilimitado":(data.remaining?.videos??"—");$("durationLimit").textContent=(l.max_duration||"—")+" segundos";$("resolutionLimit").textContent=l.resolution||"—";$("storageState").textContent=data.storage_configured?"Ligado":"Não configurado";$("retentionInfo").textContent=({free:"3 dias",starter:"7 dias",basic:"15 dias",premium:"30 dias",admin:"90 dias"})[data.plan]||"Prazo definido pelo plano";maxVideoDuration=Number(l.max_duration)||30;$("audioDuration").max=String(maxVideoDuration);$("audioDuration").value=String(maxVideoDuration);$("audioTrimHelp").textContent="O teu plano permite até "+maxVideoDuration+" segundos por vídeo. O trecho escolhido não altera a música original guardada.";if(l.resolution!=="1080p"){$("videoResolution").querySelector('option[value="1080p"]').disabled=true;}}
function renderImages(){const files=[...($("imageFiles").files||[])];const box=$("imagePreview");box.innerHTML="";if(!files.length){box.innerHTML='<span class="material-icons">add_photo_alternate</span><span>Escolhe as fotografias do teu videoclip</span>';return;}files.slice(0,30).forEach(file=>{const img=document.createElement("img");img.alt=file.name;img.src=URL.createObjectURL(file);box.appendChild(img);});const note=document.createElement("span");note.textContent=files.length+" fotografia(s) seleccionada(s)";box.appendChild(note);}
$("imageFiles").addEventListener("change",()=>{renderImages();if(generatedStoryboard){renderSceneImageAssignments();renderSceneVisualPreview();}});
function renderSceneImageAssignments(){
  const box=$("sceneImageAssignments");
  if(!generatedStoryboard||!Array.isArray(generatedStoryboard.scenes)){box.textContent="";return;}
  const files=[...($("imageFiles").files||[])];
  box.innerHTML="";
  const heading=document.createElement("strong");
  heading.textContent="Associar uma fotografia a cada cena";
  box.appendChild(heading);
  if(!files.length){const note=document.createElement("p");note.textContent="Selecciona primeiro as fotografias acima. Depois poderás escolher uma para cada cena.";box.appendChild(note);return;}
  generatedStoryboard.scenes.forEach((scene,index)=>{
    const row=document.createElement("label");
    row.className="va-scene-assignment";
    const caption=document.createElement("span");
    caption.textContent="Cena "+(scene.number||index+1);
    const select=document.createElement("select");
    select.dataset.sceneIndex=String(index);
    files.forEach((file,fileIndex)=>{
      const option=document.createElement("option");
      option.value=String(fileIndex);
      option.textContent=file.name;
      if(fileIndex===index%files.length)option.selected=true;
      select.appendChild(option);
    });
    select.addEventListener("change",renderSceneVisualPreview);
    row.append(caption,select);
    box.appendChild(row);
  });
  const note=document.createElement("p");
  note.textContent="A mesma fotografia pode ser usada em várias cenas. A ordem escolhida será aplicada na montagem do vídeo.";
  box.appendChild(note);
  renderSceneVisualPreview();
}
function renderSceneVisualPreview(){
  const box=$("sceneVisualPreview");
  if(!box)return;
  box.innerHTML="";
  if(!generatedStoryboard||!Array.isArray(generatedStoryboard.scenes))return;
  const files=[...($("imageFiles").files||[])];
  if(!files.length){box.textContent="Selecciona fotografias para veres a pré-visualização das cenas.";return;}
  const heading=document.createElement("strong");
  heading.className="va-scene-preview-heading";
  heading.textContent="Pré-visualização da sequência";
  box.appendChild(heading);
  const grid=document.createElement("div");
  grid.className="va-scene-preview-grid";
  generatedStoryboard.scenes.forEach((scene,index)=>{
    const selector=box.parentElement.querySelector('select[data-scene-index="'+index+'"]');
    const selected=selector?Number(selector.value):index%files.length;
    const file=files[selected];
    const card=document.createElement("article");
    card.className="va-scene-preview-card";
    const image=document.createElement("img");
    image.alt="Fotografia da cena "+(scene.number||index+1);
    image.src=URL.createObjectURL(file);
    const details=document.createElement("div");
    const number=document.createElement("strong");
    number.textContent="Cena "+(scene.number||index+1);
    const description=document.createElement("p");
    description.textContent=scene.setting||scene.visual_action||"Cena da história";
    const fileName=document.createElement("small");
    fileName.textContent=file.name;
    details.append(number,description,fileName);
    card.append(image,details);
    grid.appendChild(card);
  });
  box.appendChild(grid);
}
async function generateSceneVoice(index,scene,button,status,narratorSelect,characterSelect){
  const narration=(scene.narration||"").trim(),dialogue=(scene.dialogue||"").trim();
  if(!narration&&!dialogue){status.textContent="Escreve primeiro a narração ou o diálogo desta cena.";return;}
  button.disabled=true;status.textContent="A gerar voz com Gemini...";
  try{
    if(!activeProjectId){const created=await api("/projects",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:$("projectTitle").value.trim()||"Novo vídeo"})});activeProjectId=created.project_id;}
    await api("/projects/"+activeProjectId+"/tts/"+index,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({narration,dialogue,narrator_voice:narratorSelect.value,character_voice:characterSelect.value,style:"warm, natural and expressive Portuguese from Angola"})});
    status.textContent="Voz IA criada e guardada. Será incluída na geração do vídeo.";
    message("Voz IA da cena "+(index+1)+" criada.");
  }catch(error){status.textContent=error.message;}
  finally{button.disabled=false;}
}
function renderSceneEditor(){
  const box=$("sceneScriptEditor");
  if(!box)return;
  box.innerHTML="";
  if(!generatedStoryboard||!Array.isArray(generatedStoryboard.scenes))return;
  const heading=document.createElement("strong");
  heading.className="va-scene-editor-heading";
  heading.textContent="Editar roteiro cena a cena";
  box.appendChild(heading);
  const help=document.createElement("p");
  help.className="va-scene-editor-help";
  help.textContent="As alterações ficam guardadas no roteiro deste projecto e serão enviadas na geração.";
  box.appendChild(help);
  const fields=[
    ["setting","Ambiente / local"],
    ["visual_action","Acção visual"],
    ["narration","Narração"],
    ["dialogue","Diálogo"],
    ["image_prompt","Prompt visual"],
    ["camera_direction","Orientação de câmara"]
  ];
  generatedStoryboard.scenes.forEach((scene,index)=>{
    const card=document.createElement("section");
    card.className="va-scene-editor-card";
    const title=document.createElement("h4");
    title.textContent="Cena "+(scene.number||index+1);
    card.appendChild(title);
    fields.forEach(([key,label])=>{
      const wrap=document.createElement("label");
      wrap.className="va-scene-editor-field";
      const caption=document.createElement("span");
      caption.textContent=label;
      const input=document.createElement("textarea");
      input.rows=key==="dialogue"||key==="narration"?2:3;
      input.value=scene[key]||"";
      input.placeholder=label+"...";
      input.addEventListener("input",()=>{
        scene[key]=input.value;
        if(key==="setting"||key==="visual_action")renderSceneVisualPreview();
      });
      wrap.append(caption,input);
      card.appendChild(wrap);
    });
    const voiceWrap=document.createElement("div");voiceWrap.className="va-scene-editor-field va-voice-controls";const voiceCaption=document.createElement("span");voiceCaption.textContent="Voz desta cena (opcional)";const voiceInput=document.createElement("input");voiceInput.type="file";voiceInput.accept=".mp3,.wav,.m4a,.aac,.ogg,.webm,audio/*";voiceInput.dataset.voiceScene=String(index);const recordButton=document.createElement("button");recordButton.type="button";recordButton.className="va-record-button";recordButton.textContent="Gravar com microfone";const voiceNote=document.createElement("small");voiceNote.textContent="Podes gravar aqui ou carregar um ficheiro (até 30 MB).";const voiceStatus=document.createElement("small");voiceStatus.className="va-record-status";voiceStatus.setAttribute("aria-live","polite");const voicePreview=document.createElement("audio");voicePreview.controls=true;voicePreview.hidden=true;voicePreview.className="va-voice-preview";voiceInput.addEventListener("change",()=>{const previous=recordedVoiceFiles.get(index);if(previous&&previous.url)URL.revokeObjectURL(previous.url);recordedVoiceFiles.delete(index);voicePreview.pause();voicePreview.removeAttribute("src");voicePreview.hidden=true;voiceStatus.textContent=voiceInput.files[0]?"Áudio de voz seleccionado: "+voiceInput.files[0].name+" (não será usado como música de fundo).":"";});let recorder=null,stream=null,chunks=[];recordButton.addEventListener("click",async()=>{if(recorder&&recorder.state==="recording"){recordButton.disabled=true;recorder.stop();return;}if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia||typeof MediaRecorder==="undefined"){voiceStatus.textContent="Este navegador não suporta gravação. Carrega um ficheiro de áudio.";return;}try{stream=await navigator.mediaDevices.getUserMedia({audio:true});const candidates=["audio/mp4;codecs=mp4a.40.2","audio/mp4","audio/webm;codecs=opus","audio/webm","audio/ogg;codecs=opus"];const mimeType=candidates.find(type=>MediaRecorder.isTypeSupported&&MediaRecorder.isTypeSupported(type));recorder=mimeType?new MediaRecorder(stream,{mimeType}):new MediaRecorder(stream);chunks=[];recorder.ondataavailable=event=>{if(event.data&&event.data.size)chunks.push(event.data);};recorder.onstop=()=>{if(stream)stream.getTracks().forEach(track=>track.stop());stream=null;const mime=recorder.mimeType||(chunks[0]&&chunks[0].type)||"audio/webm";const ext=mime.includes("mp4")?"m4a":mime.includes("ogg")?"ogg":"webm";const blob=new Blob(chunks,{type:mime});if(blob.size>30*1024*1024){voiceStatus.textContent="Gravação acima de 30 MB. Faz uma gravação mais curta.";recordButton.textContent="Gravar novamente";recordButton.disabled=false;return;}const previous=recordedVoiceFiles.get(index);if(previous&&previous.url)URL.revokeObjectURL(previous.url);const file=new File([blob],"voice-scene-"+(index+1)+"."+ext,{type:mime});const url=URL.createObjectURL(blob);recordedVoiceFiles.set(index,{file,url});voicePreview.src=url;voicePreview.hidden=false;voiceStatus.textContent="Gravação pronta ("+Math.ceil(blob.size/1024)+" KB). Podes ouvir antes de gerar.";recordButton.textContent="Gravar novamente";recordButton.disabled=false;};recorder.onerror=()=>{voiceStatus.textContent="Não foi possível concluir a gravação.";recordButton.disabled=false;};recorder.start();recordButton.textContent="Parar gravação";voiceStatus.textContent="A gravar...";}catch(error){if(stream)stream.getTracks().forEach(track=>track.stop());stream=null;voiceStatus.textContent=error.name==="NotAllowedError"?"Autoriza o acesso ao microfone no navegador e tenta novamente.":"Não foi possível aceder ao microfone: "+error.message;}});voiceWrap.append(voiceCaption,voiceInput,recordButton,voiceNote,voiceStatus,voicePreview);card.appendChild(voiceWrap);
    const ttsWrap=document.createElement("div");ttsWrap.className="va-tts-controls";
    const narratorSelect=document.createElement("select");narratorSelect.setAttribute("aria-label","Voz do narrador");
    [["Kore","Narradora · Kore"],["Aoede","Narradora · Aoede"],["Leda","Narradora · Leda"],["Zephyr","Narrador · Zephyr"],["Charon","Narrador · Charon"]].forEach(([value,label])=>{const option=document.createElement("option");option.value=value;option.textContent=label;narratorSelect.appendChild(option);});
    const characterSelect=document.createElement("select");characterSelect.setAttribute("aria-label","Voz da personagem");
    [["Puck","Personagem · Puck"],["Fenrir","Personagem · Fenrir"],["Orus","Personagem · Orus"],["Kore","Personagem · Kore"],["Aoede","Personagem · Aoede"]].forEach(([value,label])=>{const option=document.createElement("option");option.value=value;option.textContent=label;characterSelect.appendChild(option);});
    const ttsButton=document.createElement("button");ttsButton.type="button";ttsButton.className="va-record-button va-tts-button";ttsButton.textContent="Gerar voz com Gemini";
    const ttsStatus=document.createElement("small");ttsStatus.className="va-record-status";ttsStatus.setAttribute("aria-live","polite");ttsStatus.textContent="Requer quota gratuita Gemini TTS confirmada no servidor.";
    ttsButton.addEventListener("click",()=>generateSceneVoice(index,scene,ttsButton,ttsStatus,narratorSelect,characterSelect));
    ttsButton.disabled=true;ttsButton.dataset.ttsScene=String(index);ttsStatus.textContent="A verificar acesso à quota gratuita Gemini TTS...";ttsWrap.append(narratorSelect,characterSelect,ttsButton,ttsStatus);card.appendChild(ttsWrap);
    box.appendChild(card);
  });
  api("/tts/status").then(result=>{box.querySelectorAll("button[data-tts-scene]").forEach(button=>{button.disabled=!result.enabled;const status=button.parentElement.querySelector(".va-record-status");if(status)status.textContent=result.enabled?"Gemini TTS gratuito disponível. Podes gerar a narração e o diálogo desta cena.":"Aguardando confirmação da quota gratuita Gemini TTS no Render. Nenhuma chamada será feita enquanto estiver desactivado.";});}).catch(()=>{box.querySelectorAll("button[data-tts-scene]").forEach(button=>{button.disabled=true;const status=button.parentElement.querySelector(".va-record-status");if(status)status.textContent="Não foi possível verificar a disponibilidade do Gemini TTS.";});});
}
function toggleStoryPrompt(){const story=$("videoStyle").value==="story";$("storyPrompt").placeholder=story?"Descreve a história, personagens, ambiente e o que acontece em cada cena.":"Descreve a mensagem e o ambiente que pretendes. Para transformar a descrição num roteiro de cenas, escolhe História visual.";}
$("videoStyle").addEventListener("change",toggleStoryPrompt);toggleStoryPrompt();
$("createStoryboard").addEventListener("click",async()=>{const prompt=$("storyPrompt").value.trim();if(prompt.length<20){message("Descreve a história com pelo menos 20 caracteres.",true);return;}const button=$("createStoryboard");button.disabled=true;$("storyboardPreview").textContent="A criar roteiro...";try{const data=await api("/storyboard",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({story_prompt:prompt})});clearRecordedVoiceFiles();generatedStoryboard=data.script;renderSceneImageAssignments();renderSceneVisualPreview();renderSceneEditor();const lines=[data.script.title||"Roteiro",data.script.logline||"",...(data.script.characters||[]).map(c=>"Personagem: "+c.name+" — "+c.description),...(data.script.scenes||[]).flatMap(s=>["Cena "+s.number+": "+s.setting+" | "+s.visual_action+(s.narration?" | Narração: "+s.narration:"")+(s.dialogue?" | Diálogo: "+s.dialogue:""),"PROMPT VISUAL: "+(s.image_prompt||"Prompt visual não fornecido pelo modelo."),"Câmara: "+(s.camera_direction||"Enquadramento cinematográfico")])];$("storyboardPreview").textContent=lines.join("\n");message("Roteiro criado. Revê-o e, se quiseres, carrega uma gravação de voz em cada cena.");}catch(e){generatedStoryboard=null;$("storyboardPreview").textContent="";message(e.message,true);}finally{button.disabled=false;}});
function updateAudioTrimControls(clampDuration=true){const start=Math.max(0,Number($("audioStart").value)||0);let allowed=maxVideoDuration;if(selectedAudioDuration!==null){allowed=Math.max(1,Math.min(maxVideoDuration,Math.floor(selectedAudioDuration-start)));$("audioStart").max=String(Math.max(0,Math.floor(selectedAudioDuration-1)));}$("audioDuration").max=String(allowed);const chosen=Number($("audioDuration").value)||allowed;if(clampDuration&&chosen>allowed)$("audioDuration").value=String(allowed);$("audioTrimHelp").textContent=selectedAudioDuration===null?"Escolhe o trecho a usar.":("Música: "+Math.floor(selectedAudioDuration)+" s · máximo deste trecho: "+allowed+" s.");}
$("audioStart").addEventListener("input",()=>updateAudioTrimControls(true));
$("audioDuration").addEventListener("input",()=>updateAudioTrimControls(false));
$("audioFile").addEventListener("change",()=>{const file=$("audioFile").files[0];$("audioName").textContent=file?.name||"Nenhuma música seleccionada.";selectedAudioDuration=null;audioMetadataPromise=Promise.resolve();$("audioFile").classList.remove("va-file-selected");if(!file){updateAudioTrimControls();return;}$("audioFile").classList.add("va-file-selected");const probe=document.createElement("audio");probe.preload="metadata";audioMetadataPromise=new Promise(resolve=>{probe.onloadedmetadata=()=>{if(Number.isFinite(probe.duration)){selectedAudioDuration=probe.duration;updateAudioTrimControls(true);}resolve();};probe.onerror=()=>{$("audioTrimHelp").textContent="Não foi possível ler a duração da música.";resolve();};probe.src=URL.createObjectURL(file);});});
async function upload(projectId,path,file){const form=new FormData();form.append("file",file);return api("/projects/"+projectId+"/"+path,{method:"POST",body:form});}
async function startGeneration(){const button=$("createVideo");button.disabled=true;message("A preparar o projecto...");try{if($("audioFile").files[0]){await audioMetadataPromise;if(selectedAudioDuration===null)throw new Error("Não foi possível determinar a duração da música. Escolhe outro ficheiro de áudio.");updateAudioTrimControls(true);}const images=[...$("imageFiles").files];const audio=$("audioFile").files[0];let reuseSavedProject=false;if(!images.length&&!audio&&!activeProjectId){message("A procurar fotografias e música já guardadas...");const history=await api("/history");const saved=(history.projects||[]).find(p=>p.status==="draft"&&p.image_count>0&&p.has_audio&&!p.files_expired);if(saved){activeProjectId=saved.id;reuseSavedProject=true;}else{throw new Error("Não encontrei um projecto preparado com fotografias e música guardadas. Selecciona os ficheiros para criar um novo vídeo.");}}if(!reuseSavedProject&&!images.length)throw new Error("Selecciona pelo menos uma fotografia.");if(images.length>30)throw new Error("O máximo é 30 fotografias.");if(!reuseSavedProject&&!audio){$("audioFile").focus();$("audioFile").scrollIntoView({behavior:"smooth",block:"center"});throw new Error("Falta seleccionar a música de fundo no campo Música original. Um ficheiro em Voz desta cena é apenas narração e não substitui a música.");}const style=$("videoStyle").value;const storyPrompt=$("storyPrompt").value.trim();if(style==="story"&&storyPrompt.length<20)throw new Error("Descreve a ideia da história com pelo menos 20 caracteres.");if(style==="story"&&!generatedStoryboard)throw new Error("Cria primeiro o roteiro com o botão próprio antes de reutilizar fotografias guardadas.");const sceneImageIndices=style==="story"?[...$("sceneImageAssignments").querySelectorAll("select[data-scene-index]")].map(el=>Number(el.value)):[];const voiceInputs=style==="story"?[...$("sceneScriptEditor").querySelectorAll("input[data-voice-scene]")]:[];if(style==="story"&&sceneImageIndices.length!==(generatedStoryboard.scenes||[]).length)throw new Error("Associa uma fotografia a cada cena antes de gerar o vídeo.");if(images.some(f=>f.size>12*1024*1024))throw new Error("Cada fotografia deve ter no máximo 12 MB.");if(audio&&audio.size>30*1024*1024)throw new Error("A música deve ter no máximo 30 MB.");const audioStart=Number($("audioStart").value)||0;const audioDuration=Number($("audioDuration").value)||Math.min(maxVideoDuration,selectedAudioDuration===null?maxVideoDuration:Math.floor(selectedAudioDuration-audioStart));if(audioStart<0||audioDuration<1||audioDuration>maxVideoDuration)throw new Error("Escolhe um início válido e uma duração entre 1 e "+maxVideoDuration+" segundos.");if(selectedAudioDuration!==null&&audioStart+audioDuration>selectedAudioDuration+0.05)throw new Error("O trecho ultrapassa a duração da música.");if(!activeProjectId){const created=await api("/projects",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:$("projectTitle").value.trim()||"Novo vídeo"})});activeProjectId=created.project_id;}if(!reuseSavedProject){for(let i=0;i<images.length;i++){message("A carregar fotografia "+(i+1)+" de "+images.length+"...");await upload(activeProjectId,"images",images[i]);}message("A carregar a música original...");await upload(activeProjectId,"audio",audio);}for(const voiceInput of voiceInputs){const sceneIndex=Number(voiceInput.dataset.voiceScene);const recorded=recordedVoiceFiles.get(sceneIndex);const voiceFile=(recorded&&recorded.file)||voiceInput.files[0];if(voiceFile){if(voiceFile.size>30*1024*1024)throw new Error("Cada gravação de voz deve ter no máximo 30 MB.");message("A carregar voz da cena "+(sceneIndex+1)+"...");await upload(activeProjectId,"voice/"+sceneIndex,voiceFile);}}message("A enviar o vídeo para geração...");await api("/projects/"+activeProjectId+"/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({style,resolution:$("videoResolution").value,story_prompt:storyPrompt,story_script:style==="story"?generatedStoryboard:null,scene_image_indices:style==="story"?sceneImageIndices:[],audio_start_seconds:audioStart,audio_duration_seconds:audioDuration})});message(reuseSavedProject?"Projecto recuperado! Pedido enviado para geração.":"Pedido enviado! Podes acompanhar o progresso no histórico.");await loadHistory();watchProject(activeProjectId);}catch(error){if(error.status===409&&activeProjectId){try{const current=await api("/projects/"+activeProjectId+"/status");const state=current.project?.status;if(["queued","processing"].includes(state)){message("Este projecto já foi enviado. A geração está em curso; acompanha o progresso no histórico.");await loadHistory();watchProject(activeProjectId);return;}if(state==="completed"){message("Este projecto já foi concluído. Actualiza o histórico para veres o vídeo.");await loadHistory();activeProjectId=null;button.disabled=false;return;}if(state==="failed"){message("A tentativa anterior falhou. O projecto está disponível para nova tentativa; actualiza o histórico e tenta novamente.",true);await loadHistory();button.disabled=false;return;}}catch(statusError){}}message(error.message,true);button.disabled=false;}}
$("createVideo").addEventListener("click",startGeneration);
function watchProject(id){if(pollHandle)clearInterval(pollHandle);pollHandle=setInterval(async()=>{try{const d=await api("/projects/"+id+"/status");const p=d.project;if(p.status==="completed"||p.status==="failed"){clearInterval(pollHandle);pollHandle=null;$("createVideo").disabled=false;message(p.status==="completed"?"Vídeo concluído! Já podes reproduzir ou descarregar.":("A geração falhou: "+(p.error_message||"erro desconhecido")),p.status==="failed");if(activeProjectId===id)activeProjectId=null;}await loadHistory();}catch(e){clearInterval(pollHandle);pollHandle=null;message(e.message,true);$("createVideo").disabled=false;}},5000);}
async function getVideoUrl(id){const d=await api("/projects/"+id+"/download");return d.download_url;}async function downloadProject(id){try{const url=await getVideoUrl(id);const link=document.createElement("a");link.href=url;link.download="studiomusic-video-"+id+".mp4";document.body.appendChild(link);link.click();link.remove();}catch(e){alert(e.message);}}async function previewProject(id){try{const url=await getVideoUrl(id);const player=$("videoPreviewPlayer");player.src=url;$("videoModal").hidden=false;await player.play().catch(()=>{});}catch(e){alert(e.message);}}$("closeVideo").addEventListener("click",()=>{const player=$("videoPreviewPlayer");player.pause();player.removeAttribute("src");player.load();$("videoModal").hidden=true;});$("videoModal").addEventListener("click",event=>{if(event.target.id==="videoModal")$("closeVideo").click();});
async function deleteProject(id){if(!confirm("Queres apagar este projecto e os respectivos ficheiros?"))return;try{await api("/projects/"+id,{method:"DELETE"});await loadHistory();}catch(e){alert(e.message);}}
async function loadHistory(){const box=$("historyList");try{const data=await api("/history");const projects=data.projects||[];if(!projects.length){box.innerHTML='<p class="va-muted">Ainda não tens vídeos. Cria o teu primeiro projecto acima.</p>';return;}box.innerHTML="";projects.forEach(p=>{const item=document.createElement("article");item.className="va-history-item";const info=document.createElement("div");const title=document.createElement("strong");title.textContent=p.title||"Vídeo sem título";const meta=document.createElement("small");meta.textContent=prettyStatus(p.status)+" · "+p.image_count+" imagem(ns) · "+(p.duration_seconds||"—")+" s · expira: "+formatDate(p.expires_at);const status=document.createElement("small");status.className="va-status "+(p.status==="completed"?"completed":p.status==="failed"?"failed":"");status.textContent=p.files_expired?"Ficheiros expirados":(p.error_message||"");info.append(title,meta,status);const actions=document.createElement("div");actions.className="va-actions";if(p.ready_to_download){const play=document.createElement("button");play.textContent="Reproduzir";play.addEventListener("click",()=>previewProject(p.id));actions.appendChild(play);const link=document.createElement("button");link.className="download";link.textContent="Descarregar";link.addEventListener("click",()=>downloadProject(p.id));actions.appendChild(link);}if(["queued","processing"].includes(p.status)){const state=document.createElement("span");state.className="va-muted";state.textContent="A processar...";actions.appendChild(state);}if(!["queued","processing"].includes(p.status)){const del=document.createElement("button");del.textContent="Apagar";del.addEventListener("click",()=>deleteProject(p.id));actions.appendChild(del);}item.append(info,actions);box.appendChild(item);});}catch(e){box.innerHTML='<p class="va-muted">'+e.message+'</p>';}}
$("refreshHistory").type="button";
$("refreshHistory").addEventListener("click",async()=>{
  const button=$("refreshHistory");
  if(button.disabled)return;
  const original=button.innerHTML;
  button.disabled=true;
  button.innerHTML='<span class="material-icons">refresh</span> A actualizar...';
  const box=$("historyList");
  const previous=box.innerHTML;
  box.setAttribute("aria-busy","true");
  try{
    await loadHistory();
    const note=document.createElement("p");
    note.className="va-muted";
    note.textContent="Histórico actualizado às "+new Date().toLocaleTimeString("pt-PT")+".";
    box.prepend(note);
  }catch(error){
    box.innerHTML=previous;
    message("Não foi possível actualizar o histórico: "+error.message,true);
  }finally{
    box.removeAttribute("aria-busy");
    button.disabled=false;
    button.innerHTML=original;
  }
});
(async()=>{if(!token()){location.href="login.html";return;}try{await loadLimits();await loadHistory();}catch(e){message(e.message,true);$("planName").textContent="Indisponível";}})();
