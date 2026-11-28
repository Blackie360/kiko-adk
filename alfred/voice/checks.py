"""Fixed local read-only voice tools. No shell, supplied paths, or external hosts."""
import re
import shutil
from pathlib import Path

TASKS = {
    'list_usb_devices': 'List USB devices physically connected to this Raspberry Pi. Does not include Tailnet devices.',
    'check_uptime': 'Check how long the Raspberry Pi has been running.',
    'check_disk_space': 'Check available space on the filesystem hosting Kiko.',
}

def _line(path):
    with path.open(encoding='utf-8', errors='replace') as stream:
        return ' '.join(stream.read(160).split())

def _usb_devices():
    devices = []
    for path in sorted(Path('/sys/bus/usb/devices').iterdir()):
        if not re.fullmatch(r'\d+-\d+(?:\.\d+)*', path.name):
            continue
        try:
            vendor, product = _line(path/'idVendor'), _line(path/'idProduct')
            if not all(re.fullmatch('[0-9a-fA-F]{4}', val) for val in (vendor, product)):
                continue
            if (path/'bDeviceClass').is_file() and _line(path/'bDeviceClass') == '09':
                continue
            label = ''
            if (path/'product').is_file():
                label = re.sub(r'[^\w .+()/,-]', '', _line(path/'product'))[:70]
        except OSError:
            continue
        devices.append({'id': f'{vendor}:{product}', 'label': label or 'USB device'})
        if len(devices) >= 24:
            break
    return {'devices': devices}

def run_voice_check(name, args=None):
    if name not in TASKS or args:
        return {'error': 'Only the fixed read-only checks are available from voice.'}
    try:
        if name == 'list_usb_devices':
            return _usb_devices()
        if name == 'check_uptime':
            seconds = int(float(_line(Path('/proc/uptime')).split()[0]))
            days, remainder = divmod(seconds, 86400)
            hours, remainder = divmod(remainder, 3600)
            return {'days': days, 'hours': hours, 'minutes': remainder//60}
        return {'free_gib': round(shutil.disk_usage(Path(__file__).resolve().parents[2]).free / 1024**3, 1)}
    except (OSError, ValueError, IndexError):
        return {'error': 'That read-only check is unavailable on this host.'}

def voice_check_for(transcript):
    text = ' '.join(transcript.lower().split()).rstrip('.?!')
    text = re.sub(r'^(?:(?:hey )?(?:alfred|kiko)[, ]+|can you |could you |please )+', '', text)
    text = re.sub(r' (?:(?:on|to) (?:this |the |my )?(?:raspberry pi|pi)|please)$', '', text)
    phrases = {
        'list_usb_devices': r'(?:(?:list|check|show(?: me)?|tell me) (?:all |the )?(?:connected )?usb devices(?: (?:that are )?connected)?|what usb devices are connected)',
        'check_uptime': r'(?:(?:check|show(?: me)?|tell me) (?:the |my |pi )?uptime|uptime|how long has (?:the |this )?(?:raspberry )?pi been (?:up|running))',
        'check_disk_space': r'(?:(?:check|show(?: me)?|tell me) (?:the )?(?:free |available )?disk space|how much (?:free )?disk space (?:is available|is left|do we have))',
    }
    return next((name for name, pattern in phrases.items() if re.fullmatch(pattern, text)), None)

def describe_check(name, result):
    if 'error' in result:
        return result['error']
    if name == 'list_usb_devices':
        devices = result['devices']
        if not devices:
            return 'I found no non-hub USB devices attached to this Pi.'
        labels = ', '.join(f"{d['label']} ({d['id']})" for d in devices[:5])
        suffix = f', and {len(devices)-5} more' if len(devices) > 5 else ''
        return f'I found these USB devices: {labels}{suffix}.'
    if name == 'check_uptime':
        return f"The Pi has been up for {result['days']} days, {result['hours']} hours and {result['minutes']} minutes."
    return f"Kiko's filesystem has {result['free_gib']} gigabytes free."

def spoken_task_request(utterance):
    """A complete activation phrase submits a request, never a command approval."""
    match = re.fullmatch(
        r'(?:hey\s+)?alfred[\s,.:]+start\s+(?:a\s+)?task[\s,.:—-]+(.+)',
        utterance.strip(), flags=re.I,
    )
    if not match:
        return None
    request = match.group(1).strip()
    if len(request)<4 or not any(c.isalpha() for c in request):
        return None
    return request
