'use strict';

(() => {
 const button = $('micAsk'), cancel = $('micCancel'), note = $('micNote'), prompt = $('prompt'), composer = $('composer');
 let capture = null;
 const MAX = 1024 * 1024;
 const formats = ['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus'];

 function release(session) {
  clearTimeout(session.timer);
  session.stream?.getTracks().forEach(track => track.stop());
  session.stream = null;
 }

 function reset(message) {
  capture = null;
  button.textContent = '🎙 Ask by voice';
  button.disabled = false;
  button.setAttribute('aria-pressed','false');
  cancel.hidden = true;
  note.textContent = message || '';
 }

 function discard(message) {
  if (!capture) return;
  const session = capture;
  reset(message);
  session.request.abort();
  if (session.recorder?.state === 'recording') session.recorder.stop();
  release(session);
 }

 async function submit(session) {
  release(session);
  if (capture !== session) return;
  if (!session.commit) {reset('Recording ended without sending.'); return;}
  if (!session.size) {reset('No microphone audio was captured.'); return;}
  note.textContent = 'Transcribing with Fish Audio…';
  button.disabled = true;
  try {
   const blob = new Blob(session.chunks,{type:session.recorder.mimeType || session.type});
   const response = await fetch('/api/microphone/transcribe',{
    method:'POST', headers:{'Content-Type':blob.type,'X-Kiko-Agent':'1'},
    body:blob,signal:session.request.signal
   });
   const result = await response.json();
   if (!response.ok) throw Error(result.detail || 'Transcription failed.');
   if (capture !== session || $('shell').hidden) return;
   if (document.hidden || session.chat !== current || prompt.value.trim() || $('send').disabled) {
    reset('Not sent: the conversation changed or another task started. Record again when ready.');
    return;
   }
   prompt.value = result.text;
   prompt.dispatchEvent(new Event('input'));
   reset('Submitting your voice question to chat…');
   composer.requestSubmit();
  } catch (err) {
   if (capture === session) reset(err.message || 'Could not transcribe the recording.');
  }
 }

 button.onclick = async () => {
  if (capture?.recorder?.state === 'recording') {
   button.disabled = true;
   capture.commit = true;
   capture.recorder.stop();
   return;
  }
  if (capture) return;
  if ($('send').disabled || prompt.value.trim()) {
   note.textContent = 'Start with an empty composer and wait for any current task.';
   return;
  }
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
   note.textContent = 'This browser needs microphone support and HTTPS or localhost.';
   return;
  }
  const type = formats.find(t => MediaRecorder.isTypeSupported(t));
  if (!type) {note.textContent = 'This browser has no supported recording format.'; return;}
  const session = {chat:current,chunks:[],size:0,type,request:new AbortController()};
  capture = session;
  button.disabled = true;
  cancel.hidden = false;
  note.textContent = 'Waiting for microphone permission…';
  try {
   session.stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true},video:false});
   if (capture !== session || document.hidden || $('shell').hidden) {
    release(session);
    if (capture === session) reset('Recording canceled.');
    return;
   }
   session.recorder = new MediaRecorder(session.stream,{mimeType:type,audioBitsPerSecond:64000});
   session.recorder.ondataavailable = e => {
    if (capture !== session || !e.data.size) return;
    session.size += e.data.size;
    if (session.size > MAX) {discard('Recording exceeded the size limit. Record a shorter question.'); return;}
    session.chunks.push(e.data);
   };
   session.recorder.onstop = () => {void submit(session);};
   session.recorder.onerror = () => discard('Could not record audio. Check your microphone.');
   session.recorder.start(250);
   session.timer = setTimeout(() => discard('Recording timed out. Record a question under 25 seconds.'),25000);
   button.disabled = false;
   button.textContent = 'Stop & send';
   button.setAttribute('aria-pressed','true');
   note.textContent = 'Listening. Stop & send submits the transcript automatically.';
  } catch {
   release(session);
   if (capture === session) reset('Could not open the microphone. Check browser permissions.');
  }
 };
 cancel.onclick = () => discard('Recording canceled. Nothing was sent to chat.');
 document.addEventListener('visibilitychange', () => {
  if (document.hidden) discard('Recording canceled because the tab was hidden.');
 });
 addEventListener('pagehide', () => discard('Recording canceled.'));
 new MutationObserver(() => {
  if ($('shell').hidden) discard('Recording canceled.');
 }).observe($('shell'), {attributes:true,attributeFilter:['hidden']});
})();
