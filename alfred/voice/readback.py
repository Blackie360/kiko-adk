"""Speak bounded dashboard task results with the chosen voice provider."""
import base64
import io
import re
import wave
from google import genai
from alfred.voice.gemini_live import LIVE_VOICE

def spoken_excerpt(text):
    text = re.sub(r'```[\s\S]*?(?:```|$)', ' ', text)
    text = re.sub(r'https?://\S+', ' ', text)
    text = re.sub(r'\[[^\]]*redacted[^\]]*\]', ' ', text, flags=re.I)
    text = ' '.join(re.sub(r'[`#*_<>{}\[\]]', ' ', text).split())
    return text[:720].rsplit(' ', 1)[0] + ' See the dashboard for the full result.' if len(text) > 720 else text

async def gemini_task_speak(text, key):
    client = genai.Client(api_key=key, vertexai=False, http_options={'api_version':'v1beta'})
    try:
        interaction = await client.aio.interactions.create(
            model='gemini-3.8-flash-tts',
            input=[{'type':'user_input','content':[{'type':'text','text':text,
                'annotations':[{'type':'speech_metadata','style':'calm and concise'}]}]}],
            response_format={'type':'audio'},
            generation_config={'speech_config':[{'voice':LIVE_VOICE}]})
        data = base64.b64decode(interaction.output_audio.data, validate=True)
        if not data or len(data) > 4_000_000:
            raise ValueError('Unexpected TTS response size')
        if data.startswith(b'RIFF') and data[8:12] == b'WAVE':
            return data
        # The TTS model may return raw, little-endian 24 kHz PCM.
        if len(data) % 2 or not (interaction.output_audio.mime_type or '').lower().startswith(('audio/l16','audio/pcm')):
            raise ValueError('Unexpected TTS audio format')
        output = io.BytesIO()
        with wave.open(output,'wb') as wav:
            wav.setparams((1,2,24000,0,'NONE','not compressed'))
            wav.writeframes(data)
        return output.getvalue()
    finally:
        await client.aio.aclose()
        client.close()
