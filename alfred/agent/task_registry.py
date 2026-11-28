"""Read-only views of the existing server-owned run/channel registry."""
from alfred.agent.command_audit import sanitize

ACTIVE = ('running', 'waiting', 'cancelling')
STATUS_QUERIES = frozenset({'status', '/status', 'tasks', '/tasks', 'task status',
    'what tasks are running', 'what task is running', 'what is running',
    "what's running", 'show running tasks', 'show tasks', 'running tasks',
    "what are you working on", 'what task are you working on', 'what tasks are you working on',
    'what are you doing', 'are you up', 'are you there', 'hi', 'hello', 'hey',
    "how's it going", 'how is it going', 'any update', 'any updates', 'are you done', 'done yet', 'progress'})


def is_status_query(text):
    normalized=' '.join(text.strip().lower().replace('’', "'").rstrip('?! .').split())
    if normalized.startswith('kiko '):normalized=normalized[5:]
    elif normalized.startswith('kiko, '):normalized=normalized[6:]
    return normalized in STATUS_QUERIES


def active_tasks(db, *, secrets=(), instance=None, sender=None, owners=()):
    # The authenticated dashboard is the existing installation administrator.
    # A WhatsApp caller must be scoped by trusted config, never model arguments.
    if sender is not None and (not instance or sender not in owners):
        return []
    rows = db.execute("""SELECT r.id,r.chat,r.status,COALESCE(c.channel,'dashboard') AS channel,
        h.title FROM runs r JOIN chats h ON h.id=r.chat
        LEFT JOIN run_channels c ON c.run=r.id
        WHERE r.status IN ('running','waiting','cancelling') ORDER BY r.rowid DESC""")
    result=[]
    for row in rows:
        if row['channel'] not in ('dashboard','whatsapp'): continue
        if sender is not None:
            if row['channel']=='whatsapp':
                mappings=db.execute('SELECT instance,sender FROM whatsapp_chats WHERE chat=?',(row['chat'],)).fetchall()
                if not mappings or any(m['instance']!=instance or m['sender']!=sender for m in mappings):continue
            else:
                # Shared dashboard login has no per-person ownership mapping. Only
                # the sole configured WhatsApp owner can view its task summaries.
                if len(owners)!=1:continue
                if db.execute('SELECT 1 FROM whatsapp_chats WHERE chat=?',(row['chat'],)).fetchone():continue
        title=sanitize(row['title'] or 'Untitled task', secrets)
        title=' '.join(''.join(c if c.isprintable() else ' ' for c in title).split())[:80]
        result.append({'id':row['id'],'channel':row['channel'],'status':row['status'],'title':title})
        if len(result)>=8:break
    return result


def status_text(tasks, *, dashboard_visible=True):
    labels={'running':'running','waiting':'waiting for approval','cancelling':'stopping'}
    lines=[f"{'Web' if t['channel']=='dashboard' else 'WhatsApp'}: {t['title']} — {labels[t['status']]}." for t in tasks]
    if not lines:lines=["I’m here. No tasks are running that I can show you."]
    if not dashboard_visible:lines.append('Web task details are unavailable because dashboard ownership is shared.')
    return '\n'.join(lines)

COMMAND_QUERIES = frozenset({'/commands','commands','what commands are running',
    'what command is running','what commands are you running','show running commands',
    'command status','what commmads its running'})


def is_command_query(text):
    return ' '.join(text.strip().lower().replace('’', "'").rstrip('?! .').split()) in COMMAND_QUERIES


def command_summary(command, secrets=()):
    # Exact fixed literals only. Never echo arbitrary executable names, arguments,
    # environment assignments, paths, expansions, quoted data or command output.
    safe = {'uptime','free -h','df -h','df -h /','docker ps',
            'systemctl --failed --no-pager'}
    if command in safe and sanitize(command,secrets)==command:return command
    health='uptime; free -h; df -h /; docker ps --format "{{.Names}} {{.Status}}"; systemctl --failed --no-pager'
    if command==health and sanitize(command,secrets)==command:return 'Fixed Pi health check'
    return 'Shell command (details hidden; review in the private dashboard)'


def active_commands(db, tasks, pending, gates, queued, secrets=()):
    result=[]
    for task in tasks:
        rid=task['id'];commands=[]
        for aid,details in pending.items():
            gate=gates.get(aid)
            if details['rid']==rid and gate and gate[0]==rid and not gate[1].done():
                commands.append({'state':'waiting for approval','summary':command_summary(details['command'],secrets)})
        for item in queued.values():
            if item['run']==rid:commands.append({'state':'waiting for shell lock','summary':item['summary']})
        for row in db.execute("SELECT status,command FROM command_audit WHERE run=? AND finished IS NULL AND status IN ('starting','running') ORDER BY started",(rid,)):
            commands.append({'state':'running' if row['status']=='running' else 'preparing',
                             'summary':command_summary(row['command'],secrets)})
        result.append({'id':rid,'channel':task['channel'],'commands':commands[:8]})
    return result


def command_status_text(tasks, dashboard_visible=True):
    lines=[]
    for task in tasks:
        label='Web' if task['channel']=='dashboard' else 'WhatsApp'
        if not task['commands']:lines.append(f"{label} ({task['id'][:8]}): no active command.")
        for command in task['commands']:
            lines.append(f"{label} ({task['id'][:8]}): {command['state']} — {command['summary']}.")
    if not lines:lines=['No active commands visible to you.']
    if not dashboard_visible:lines.append('Web command details are unavailable because dashboard ownership is shared.')
    return '\n'.join(lines)[:3000]
