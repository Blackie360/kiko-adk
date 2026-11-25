'use strict';

class ReplyVoice {
 constructor({synthesis, Utterance, storage, status, speaking, cloud}){
  Object.assign(this,{synthesis,Utterance,storage,status,speaking,cloud});
  this.pending=null;this.epoch=0;this.cloudAvailable=false;
  try{this.cloudConsent=storage.getItem('piops.fishVoiceConsent')==='on';}catch{this.cloudConsent=false;}
  try{this.enabled=storage.getItem('piops.spokenReplies')!=='off';}catch{this.enabled=true;}
 }
 get supported(){return (!!this.synthesis && typeof this.Utterance==='function') || this.wantsCloud;}
 get wantsCloud(){return this.enabled&&this.cloudAvailable&&this.cloudConsent;}
 setCloud(enabled){
  this.cloudConsent=enabled;
  try{this.storage.setItem('piops.fishVoiceConsent',enabled?'on':'off');}catch{}
  if(!enabled&&this.cloudAbort)this.stop();
 }
 setEnabled(enabled){
  this.enabled=enabled;
  try{this.storage.setItem('piops.spokenReplies',enabled?'on':'off');}catch{}
  if(!enabled)this.clear();
  this.status(enabled?'New answers are read aloud.':'Spoken replies muted.');
 }
 expect(chat,run,ticket){if(this.enabled&&this.supported&&chat&&run)this.pending={chat,run,ticket};}
 observe(chat,runs){
  if(this.pending?.chat!==chat)return;
  const reply=runs.find(r=>r.id===this.pending.run);
  if(!reply||!['complete','partial','failed','cancelled','interrupted'].includes(reply.status))return;
  const ticket=this.pending.ticket;
  this.pending=null;
  if(typeof reply.answer!=='string'||!reply.answer.trim())return;
  if(ticket&&this.wantsCloud)this.sayCloud(reply.id,ticket,reply.answer);
  else this.say(reply.answer);
 }
 clear(){this.pending=null;this.stop();}
 stop(){
  this.epoch++;
  if(this.cloudAbort){this.cloudAbort.abort();this.cloudAbort=null;}
  if(this.active)this.synthesis?.cancel();
  this.active=null;
  this.speaking(false);
 }
 async sayCloud(run,ticket,fallback){
  this.stop();
  const epoch=this.epoch,controller=new AbortController();
  this.cloudAbort=controller;
  this.status('Preparing Fish Audio reply…');
  try{
   await this.cloud(run,ticket,controller.signal,()=>{
    if(this.epoch===epoch){this.speaking(true);this.status('Reading the answer with Fish Audio…');}
   });
   if(this.epoch===epoch){this.stop();this.status('New answers are read aloud.');}
  }catch{
   if(this.epoch!==epoch)return;
   this.stop();
   if(this.synthesis&&typeof this.Utterance==='function')this.say(fallback);
   else this.status('Fish Audio playback was unavailable. The text reply is still on screen.');
  }
 }
 say(text){
  if(!this.enabled||!this.synthesis||typeof this.Utterance!=='function')return;
  this.stop();
  const local=this.synthesis.getVoices().filter(voice=>voice.localService&&/^en(?:-|$)/i.test(voice.lang));
  const voice=local.find(v=>v.default)||local[0];
  if(!voice){
   this.status('No local English voice is installed on this device. The text reply is still available.');
   return;
  }
  const plain=text.replace(/~~~[\s\S]*?(?:~~~|$)|```[\s\S]*?(?:```|$)/g,' Code is on screen. ')
   .replace(/\[([^\]]+)\]\(https?:\/\/[^\s)]+\)/g,'$1')
   .replace(/https?:\/\/\S+/g,'link on screen')
   .replace(/[*_`#>|]/g,' ').replace(/\s+/g,' ').trim();
  if(!plain)return;
  // Short chunks avoid engines that time out on long replies.
  const chunks=(plain.slice(0,4500).match(/.{1,210}(?:\s|$)|.{1,210}/gu)||[]);
  if(plain.length>4500)chunks.push('The rest of the answer is on screen.');
  const epoch=this.epoch;
  const next=()=>{
   if(this.epoch!==epoch)return;
   const chunk=chunks.shift();
   if(!chunk){this.stop();this.status('New answers are read aloud.');return;}
   const utterance=new this.Utterance(chunk.trim());
   Object.assign(utterance,{voice,lang:voice.lang,pitch:1.55,rate:1.08});
   utterance.onstart=()=>{if(this.epoch===epoch){this.speaking(true);this.status('Reading the answer aloud…');}};
   utterance.onend=()=>{if(this.epoch===epoch){this.active=null;next();}};
   const unavailable=event=>{
    if(this.epoch!==epoch)return;
    this.stop();
    this.status(event?.error==='not-allowed'
     ?'Browser blocked speech. Allow sound for this site, then send your next question.'
     :'Speech was unavailable. The text reply is still on screen.');
   };
   utterance.onerror=unavailable;this.active=utterance;
   try{this.synthesis.speak(utterance);}catch{unavailable();}
  };
  next();
 }
}

if(typeof module!=='undefined')module.exports=ReplyVoice;
else globalThis.ReplyVoice=ReplyVoice;
