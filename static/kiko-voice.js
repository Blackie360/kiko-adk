window.bindKikoVoice=({$,api,setOrb,isWorking,startTask})=>{
 const button=$('liveVoice'),mute=$('liveMute'),mode=$('liveMode'),status=$('voiceStatus'),transcript=$('liveTranscript');
 const review=$('voiceTaskReview'), stopReadback=$('stopReadback');
 let session=null,lastSpoken='',lastMode='gemini',draft=null,taskAudio=null;
 function clearReadback(message){
  draft?.ctx?.close().catch(()=>{});draft=null;
  const item=taskAudio;taskAudio=null;
  if(item){
   item.abort.abort();
   if(item.live){if(item.playing&&item.live.playing.delete(item.playing)){item.playing.onended=null;try{item.playing.stop();}catch{};if(!item.live.playing.size)item.live.next=0;}}
   else item.ctx?.close().catch(()=>{});
  }
  stopReadback.hidden=true;
  if(message)say(message);
 }
 stopReadback.onclick=()=>clearReadback('Task readback off. The task keeps running.');
 function submitted(rid,cid){
  const item=draft;draft=null;
  if(!item)return;
  taskAudio={...item,rid,cid,abort:new AbortController()};
  stopReadback.hidden=false;say('Task sent. I’ll read the result when it finishes.');
 }
 async function maybeStartSpokenTask(s,utterance){
  if(session!==s||s.muted||!(/^(?:hey\s+)?alfred[\s,.:]+start\s+(?:a\s+)?task[\s,.:—-]+.+$/i.test(utterance.trim())))return false;
  if(s.startingTask||taskAudio||isWorking()){say('A task is already in progress. No new task started.');return true;}
  s.startingTask=true;
  try{
   const task=await startTask(utterance,s.abort.signal);
   if(session!==s)return true;
   lastSpoken='';review.hidden=true;
   taskAudio={ctx:s.ctx,mode:s.mode,rid:task.rid,cid:task.cid,abort:new AbortController(),live:s};
   stopReadback.hidden=false;say('Task started. I’ll read the result when it’s ready.');
  }catch(e){
   if(session===s)say(e.name==='AbortError'?'Task submission ended.':'Could not start the task. Check the dashboard before retrying.');
  }finally{s.startingTask=false;}
  return true;
 }
 async function observe(cid,runs){
  const item=taskAudio;
  if(!item||item.cid!==cid||item.requested||document.hidden)return;
  const run=runs.find(r=>r.id===item.rid);
  if(!run)return;
  if(run.status==='waiting'){say('Task paused. Review the exact command in its approval card.');return;}
  if(['running','cancelling'].includes(run.status))return;
  item.requested=true;say('Reading the finished task…');
  try{
   const r=await fetch('/api/voice/task-result/'+encodeURIComponent(item.rid),{
    method:'POST',headers:{'Content-Type':'application/json','X-Kiko-Agent':'1'},
    signal:item.abort.signal,body:JSON.stringify({mode:item.mode})});
   if(!r.ok)throw Error();
   const buffer=await item.ctx.decodeAudioData(await r.arrayBuffer());
   if(taskAudio!==item||document.hidden)return;
   if(item.live){
    item.playing=play(item.live,buffer,()=>{if(taskAudio===item)clearReadback('Task result read aloud. Listening…');});
   }else{
    const audio=item.ctx.createBufferSource();audio.buffer=buffer;audio.connect(item.ctx.destination);
    audio.onended=()=>{if(taskAudio===item)clearReadback('Task result read aloud.');};audio.start();
   }
  }catch{if(taskAudio===item)clearReadback('Audio unavailable. Your result is in the task panel.');}
 }
 function keepSpoken(text,append=false){
  if(!text)return;
  lastSpoken=(append?lastSpoken+text:text).slice(0,1200);
  review.hidden=false;
 }
 review.onclick=()=>{
  if(!lastSpoken.trim())return;
  const prompt=$('prompt');
  if(prompt.value.trim()&&prompt.value.trim()!==lastSpoken.trim()){
   say('Your text draft is still there. Clear it first to copy the voice request.');return;
  }
  const spoken=lastSpoken.trim();
  clearReadback();
  try{
   const ctx=new context();ctx.resume().catch(()=>{});
   draft={ctx,mode:lastMode};
  }catch{}
  stop('Review your spoken task, then select Send. Approve any sudo command in the dashboard.');
  prompt.value=spoken;prompt.dispatchEvent(new Event('input'));prompt.focus();
  lastSpoken='';review.hidden=true;
 };
 const say=text=>status.textContent=text;
 const context=window.AudioContext||window.webkitAudioContext;
 const OPEN=1;
 function playbackClear(s){
  for(const node of s.playing){node.onended=null;try{node.stop();}catch{}}
  s.playing.clear();s.next=0;
 }
 function stop(message='Live voice ended. Microphone off.'){
  const s=session;session=null;
  if(s){
   if(taskAudio?.live===s)clearReadback();
   clearTimeout(s.timer);s.abort.abort();s.socket?.close();
   s.stream?.getTracks().forEach(t=>t.stop());s.mic?.disconnect();
   playbackClear(s);s.ctx.close().catch(()=>{});
  }
  button.textContent='◉ Start voice';mute.hidden=true;mute.textContent='Mute mic';
  document.body.classList.remove('live');setOrb(isWorking()?'working':'idle');say(message);
 }
 function play(s,buf,onEnded){
  if(session!==s)return;
  const source=s.ctx.createBufferSource();
  source.buffer=buf;source.connect(s.ctx.destination);
  s.next=Math.max(s.ctx.currentTime+.04,s.next);
  source.start(s.next);s.next+=buf.duration;s.playing.add(source);
  source.onended=()=>{s.playing.delete(source);if(session===s&&!s.playing.size){s.next=0;setOrb('listening');say(s.muted?'Microphone muted.':'Listening…');}onEnded?.();};
  setOrb('speaking');say('Alfred is speaking…');return source;
 }
 function pcm(s,bytes){
  const ints=new Int16Array(bytes);if(!ints.length)return;
  const buffer=s.ctx.createBuffer(1,ints.length,24000);
  const out=buffer.getChannelData(0);for(let i=0;i<ints.length;i++)out[i]=ints[i]/32768;
  play(s,buffer);
 }
 function show(s,who,text,append=false){
  if(!text)return;
  if(append&&s.last===who)s.words=(s.words+text).slice(-1800);
  else{s.words=text;s.last=who;}
  transcript.textContent=(who==='you'?'You: ':'Alfred: ')+s.words;
 }
 function gemini(s){
  const url=new URL('/api/voice/gemini-live',location.href);url.protocol=location.protocol==='https:'?'wss:':'ws:';
  const ws=s.socket=new WebSocket(url);ws.binaryType='arraybuffer';
  ws.onmessage=({data})=>{
   if(session!==s)return;
   if(data instanceof ArrayBuffer){pcm(s,data);return;}
   let event;try{event=JSON.parse(data);}catch{return;}
   if(event.type==='ready'){s.ready=true;setOrb('listening');say('Listening with Gemini Live · Puck');}
   if(event.type==='transcript'){
    if(event.who==='you'){
     keepSpoken(event.text,s.heardPart);
     s.heardPart=true;
    }
    show(s,event.who,event.text,true);
   }
   if(event.type==='done'){
    const utterance=s.heardPart?lastSpoken:'';
    s.last='';s.heardPart=false;
    if(utterance)void maybeStartSpokenTask(s,utterance);
   }
   if(event.type==='interrupted'){s.heardPart=false;playbackClear(s);}
   if(event.type==='error'||event.type==='ended')stop(event.text);
  };
  ws.onclose=()=>{if(session===s)stop('Gemini Live connection closed. Start again or use text.');};
 }
 function wave(parts){
  const n=parts.reduce((a,b)=>a+b.byteLength,0),out=new Uint8Array(44+n),v=new DataView(out.buffer);
  for(const [offset,label] of [[0,'RIFF'],[8,'WAVEfmt '],[36,'data']])for(let i=0;i<label.length;i++)out[offset+i]=label.charCodeAt(i);
  v.setUint32(4,n+36,true);v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);v.setUint32(40,n,true);
  let at=44;for(const p of parts){out.set(new Uint8Array(p),at);at+=p.byteLength;}
  const pieces=[];for(let i=0;i<out.length;i+=8192)pieces.push(String.fromCharCode(...out.subarray(i,i+8192)));
  return btoa(pieces.join(''));
 }
 function clearTurn(s){s.frames=[];s.pre=[];s.loud=0;s.quiet=0;}
 async function fishTurn(s,parts){
  s.busy=true;s.stream.getAudioTracks().forEach(t=>t.enabled=false);
  say('Transcribing with Fish Audio…');setOrb('connecting');
  let warning='';
  try{
   const r=await fetch('/api/voice/fish-turn',{method:'POST',signal:s.abort.signal,
    headers:{'Content-Type':'application/json','X-Kiko-Agent':'1'},
    body:JSON.stringify({audio:wave(parts),history:s.history})});
   const d=await r.json();if(session!==s)return;
   if(!r.ok)throw Error(d.detail||'Fish Audio voice turn failed.');
   keepSpoken(d.heard);show(s,'you',d.heard);show(s,'kiko',d.answer);
   if(d.task_request){await maybeStartSpokenTask(s,d.heard);return;}
   if(d.heard&&d.answer)s.history=[...s.history,{role:'user',text:d.heard},{role:'assistant',text:d.answer}].slice(-6);
   if(d.audio){
    const bytes=Uint8Array.from(atob(d.audio),c=>c.charCodeAt(0));
    const decoded=await s.ctx.decodeAudioData(bytes.buffer);
    play(s,decoded);
   }else warning=d.warning||'No speech recognized. Try again.';
  }catch(e){if(session===s)warning=e.name==='AbortError'?'Voice turn stopped.':(e.message||'Voice turn failed.');}
  finally{
   if(session===s){s.busy=false;s.stream.getAudioTracks().forEach(t=>t.enabled=!s.muted);if(warning)say(warning);else if(!s.playing.size)say('Listening with Fish Audio…');}
  }
 }
 function loudFrame(bytes){const samples=new Int16Array(bytes);let sum=0;for(const x of samples)sum+=x*x;return Math.sqrt(sum/samples.length)>420;}
 function fishFrame(s,bytes){
  if(s.busy||s.playing.size)return;
  const loud=loudFrame(bytes);
  if(!s.frames.length){
   s.pre.push(bytes);if(s.pre.length>12)s.pre.shift();
   s.loud=loud?s.loud+1:0;
   if(s.loud===5){s.frames=s.pre;s.pre=[];say('Hearing your voice…');setOrb('hearing');}
   return;
  }
  s.frames.push(bytes);s.quiet=loud?0:s.quiet+1;
  if(s.quiet>=36||s.frames.length>=750){
   const frames=s.frames;clearTurn(s);
   if(frames.length>=18)fishTurn(s,frames);
  }
 }
 async function start(){
  if(session){stop();return;}
  clearReadback();lastMode=mode.value;
  if(!context||!navigator.mediaDevices?.getUserMedia){say('Use a browser with microphone access over HTTPS or localhost.');return;}
  const s=session={mode:mode.value,ctx:new context(),playing:new Set(),next:0,abort:new AbortController(),history:[]};
  clearTurn(s);button.textContent='End voice';transcript.textContent='';lastSpoken='';review.hidden=true;
  say('Starting voice…');setOrb('connecting');
  try{
   await s.ctx.resume();
   const config=await api('voice/config');
   if(session!==s)return;
   if(!config.gemini){stop('Connect Gemini in Settings before starting voice.');return;}
   if(s.mode==='fish'&&!config.fish){stop(config.fish_env_note||'Configure your Fish Audio key and voice ID first.');$('fishVoiceDialog').showModal();return;}
   const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
   if(session!==s){stream.getTracks().forEach(t=>t.stop());return;}
   s.stream=stream;await s.ctx.audioWorklet.addModule('/static/kiko-mic.js?v=1');
   if(session!==s)return;
   s.mic=new AudioWorkletNode(s.ctx,'kiko-mic');s.ctx.createMediaStreamSource(stream).connect(s.mic);
   const silent=s.ctx.createGain();silent.gain.value=0;s.mic.connect(silent).connect(s.ctx.destination);
   s.mic.port.onmessage=({data})=>{
    if(session!==s||s.muted)return;
    if(s.mode==='fish')fishFrame(s,data);
    else if(!s.playing.size&&s.ready&&s.socket?.readyState===OPEN&&s.socket.bufferedAmount<32000){
     s.socket.send(data);
     if(loudFrame(data)){s.geminiLoud=(s.geminiLoud||0)+1;s.geminiQuiet=0;if(s.geminiLoud>=5)s.geminiSpeaking=true;}
     else{s.geminiLoud=0;if(s.geminiSpeaking&&(s.geminiQuiet=(s.geminiQuiet||0)+1)>=45){s.geminiSpeaking=false;s.socket.send('turn-end');}}
    }
   };
   document.body.classList.add('live');mute.hidden=false;
   if(s.mode==='gemini')gemini(s);else{say('Listening with Fish Audio…');setOrb('listening');}
   s.timer=setTimeout(()=>{if(session===s)stop('Voice session timed out. Start again.');},300000);
  }catch(e){if(session===s)stop(e.name==='NotAllowedError'?'Allow microphone access to use voice.':'Voice could not start in this browser. Try Chrome on this Mac.');}
 }
 button.onclick=start;
 mute.onclick=()=>{
  const s=session;if(!s?.stream)return;
  s.muted=!s.muted;s.stream.getAudioTracks().forEach(t=>t.enabled=!s.muted&&!s.busy);
  mute.textContent=s.muted?'Unmute mic':'Mute mic';
  if(s.muted){clearTurn(s);s.geminiSpeaking=false;s.geminiLoud=0;s.geminiQuiet=0;if(s.socket?.readyState===OPEN)s.socket.send('mute');}
  say(s.muted?'Microphone muted.':'Listening…');
 };
 mode.onchange=()=>{localStorage.setItem('kikoLiveMode',mode.value);stop('Mode changed. Select Start voice to begin.');};
 mode.value=localStorage.getItem('kikoLiveMode')==='fish'?'fish':'gemini';
 $('fishVoiceOpen').onclick=()=>$('fishVoiceDialog').showModal();
 $('fishVoiceClose').onclick=()=>$('fishVoiceDialog').close();
 $('fishVoiceForm').onsubmit=async e=>{
  e.preventDefault();$('fishVoiceError').textContent='';
  try{await api('voice/config',{key:$('fishKey').value,voice_id:$('fishVoiceId').value});
   $('fishKey').value='';$('fishVoiceDialog').close();say('Fish Audio configuration saved.');}
  catch(e){$('fishVoiceError').textContent=e.message;}
 };
 window.addEventListener('pagehide',()=>{clearReadback();stop();});
 document.addEventListener('visibilitychange',()=>{if(document.hidden){clearReadback();if(session)stop('Voice paused when you switched away. Microphone off.');}});
 return {stop,submitted,observe,clearReadback,get hasDraft(){return Boolean(draft);},get active(){return Boolean(session);}};
};
