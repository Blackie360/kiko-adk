class KikoMic extends AudioWorkletProcessor {
 constructor(){super();this.phase=0;this.sum=0;this.count=0;this.frame=new Int16Array(320);this.at=0;}
 process(inputs){
  for(const x of inputs[0]?.[0]||[]){
   this.sum+=x;this.count++;this.phase+=16000;
   if(this.phase<sampleRate)continue;
   this.phase-=sampleRate;
   this.frame[this.at++]=Math.max(-32768,Math.min(32767,Math.round(this.sum/this.count*32768)));
   this.sum=0;this.count=0;
   if(this.at===320){this.port.postMessage(this.frame.buffer,[this.frame.buffer]);this.frame=new Int16Array(320);this.at=0;}
  }
  return true;
 }
}
registerProcessor('kiko-mic',KikoMic);
